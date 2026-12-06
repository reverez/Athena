"""Shared safety layer for supervised experiment scripts (Invoke-Qwen36Canary.py, Measure-Qwen36Prefill.py).

It reuses the existing mechanisms: resource_supervisor (sampling and policy), hermeslab.ownership (pid + create
time + name records), and the Job Object pattern of hermeslab.sandbox (suspended start, assign, resume,
kill-on-close). It adds what the PR #1 review found missing:

- SupervisorAbort derives from BaseException, so a probe handler written as `except Exception` cannot swallow it.
  The abort is latched: Supervision.check() raises again before any new work starts.
- Supervision.run() passes a cancellation Event to the worker. When a tick fails it sets the Event and joins the
  worker. Supervision.close() terminates every owned process that is still alive, so the caller can release the
  lease only after cleanup (see Supervision.cleanup_ok).
- run_tree() places the command in a kill-on-close Job Object before it can create children, so grandchildren that
  detach or outlive their parent are still contained.
- admit_host_budget() never lets an explicit budget bypass the RAM cap. Callers re-run it after taking the lease and
  before every launch.
- verify_model() checks a model file against its pinned record (config/model-*.json) and its download receipt.
- Exit codes and run statuses distinguish success, expected model-negative results, refusals, operational failures
  and aborts.

Second review (cleanup is proven, never assumed):
- stop_and_verify_engine() never trusts engine.stop() alone: an exception or a missing stop report is a failure, and
  it independently checks that every owned engine process is gone, no engine runs and the port is free.
- Workers are HTTP-only or process-owning. run_tree() marks its worker as process-owning and refuses to launch once
  the run is cancelled or closed; cleanup is not clean while a process-owning worker is still alive.
- tree_outcome() evaluates a harness's exit code together with its result file.
- settle_lease() releases the lease only on a clean verdict; otherwise it writes the durable recovery barrier
  (hermeslab.lease.require_recovery), which blocks every later lease.acquire() even after this process exits.
"""
import hashlib
import json
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil

import resource_supervisor as rs
from hermeslab import lease, ownership, sandbox
from hermeslab.engine import engines_running, port_free
from hermeslab import paths

ROOT = Path(__file__).resolve().parents[1]

# Exit codes. 1 is "ran correctly, but the model failed at least one expected behaviour": a result, not a crash.
EXIT_OK, EXIT_MODEL_NEGATIVE, EXIT_REFUSED, EXIT_FAILED, EXIT_ABORTED = 0, 1, 2, 3, 4
EXIT_CANCELLED = 130
STATUS_EXIT = {"completed": EXIT_OK, "completed_model_negative": EXIT_MODEL_NEGATIVE, "refused": EXIT_REFUSED,
               "failed": EXIT_FAILED, "partial": EXIT_FAILED, "aborted": EXIT_ABORTED, "cancelled": EXIT_CANCELLED}

# Contains harness and Hermes process trees. Generous limits: the job exists for containment, not for throttling.
TREE_JOB_MEMORY_MIB = 8192
TREE_JOB_MAX_PROCESSES = 64


class SupervisorAbort(BaseException):
    """The resource supervisor ordered an abort. Must end the run; ordinary `except Exception` does not catch it."""


# --------------------------------------------------------------------------- outcomes and status

def outcome(passed, error=None):
    """Probe outcome: 'error' (operational: exception, timeout, missing result), 'pass', or 'model_negative'."""
    if error is not None:
        return "error"
    return "pass" if passed else "model_negative"


def run_status(outcomes, aborted=False, fatal_error=None, refused=None):
    """Overall status from probe outcomes. Any operational error makes the run partial (or failed if nothing ran)."""
    if refused:
        return "refused"
    if aborted:
        return "aborted"
    outcomes = list(outcomes)
    if fatal_error is not None:
        return "partial" if any(o in ("pass", "model_negative") for o in outcomes) else "failed"
    if "error" in outcomes:
        return "partial" if any(o in ("pass", "model_negative") for o in outcomes) else "failed"
    if not outcomes:
        return "failed"
    return "completed_model_negative" if "model_negative" in outcomes else "completed"


def exit_code(status, cleanup_ok=True):
    """Status code; an unclean cleanup is an operational failure (an abort stays an abort)."""
    if not cleanup_ok and status not in ("aborted", "cancelled"):
        return EXIT_FAILED
    return STATUS_EXIT[status]


# --------------------------------------------------------------------------- admission and identity

def admit_host_budget(available_gib, requested_mib=None, reserve_gib=3.5, overhead_gib=4.5, cap_mib=8 * 1024,
                      floor_mib=1024):
    """Largest host budget that keeps `reserve_gib` free after `overhead_gib`, capped at `cap_mib`.
    An explicit request is accepted only if it fits under the same cap; it is never silently raised or shrunk."""
    safe_max = int(max(0.0, available_gib - reserve_gib - overhead_gib) * 1024)
    limit = min(safe_max, cap_mib)
    rec = {"available_gib": round(available_gib, 2), "reserve_gib": reserve_gib, "overhead_gib": overhead_gib,
           "cap_mib": cap_mib, "limit_mib": limit, "requested_mib": requested_mib}
    if requested_mib is not None and requested_mib > limit:
        return {**rec, "selected_mib": None, "reason": f"requested {requested_mib} MiB exceeds the admissible {limit} MiB"}
    selected = limit if requested_mib is None else requested_mib
    if selected < floor_mib:
        return {**rec, "selected_mib": None, "reason": f"admissible budget {selected} MiB is below {floor_mib} MiB"}
    return {**rec, "selected_mib": selected, "reason": "admitted"}


def sha256_file(path, block=64 * 2**20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(block), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_utc(text):
    return datetime.fromisoformat(text).astimezone(timezone.utc).timestamp()


def verify_model(path: Path, meta_path: Path, receipt_path: Path = None, full_hash=False):
    """Check `path` against the pinned record (size, sha256) and its verified download receipt.

    Without full_hash: the receipt must say verified with the pinned sha256 and size, the file size must match, and
    the file must not have been modified after the receipt's verification time. With full_hash: rehash the file.
    Returns {"ok": bool, "reason": str, ...}."""
    path, meta_path = Path(path), Path(meta_path)
    receipt_path = Path(receipt_path) if receipt_path else path.with_name(path.name + ".download.json")
    rec = {"path": str(path), "meta": str(meta_path), "receipt": str(receipt_path), "full_hash": full_hash}
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        pin = [f for f in meta["files"] if f["rfilename"] == path.name]
        if len(pin) != 1:
            return {**rec, "ok": False, "reason": "file not pinned exactly once in the model record"}
        size, digest = int(pin[0]["size"]), pin[0]["lfs"]["sha256"].lower()
        rec.update(repo=meta.get("repo"), revision=meta.get("revision"), pinned_size=size, pinned_sha256=digest)
        st = path.stat()
        if st.st_size != size:
            return {**rec, "ok": False, "reason": f"size {st.st_size} != pinned {size}"}
        if full_hash:
            got = sha256_file(path)
            return {**rec, "ok": got == digest, "sha256": got,
                    "reason": "sha256 matches pin" if got == digest else "sha256 differs from pin"}
        r = json.loads(receipt_path.read_text(encoding="utf-8"))
        if r.get("status") != "verified":
            return {**rec, "ok": False, "reason": f"receipt status {r.get('status')!r}"}
        if (r.get("sha256_expected", "").lower(), r.get("sha256_actual", "").lower()) != (digest, digest):
            return {**rec, "ok": False, "reason": "receipt sha256 does not match the pin"}
        if int(r.get("size", -1)) != size or (r.get("repo"), r.get("revision")) != (meta.get("repo"), meta.get("revision")):
            return {**rec, "ok": False, "reason": "receipt size/repo/revision does not match the pin"}
        if st.st_mtime > _parse_utc(r["finished"]) + 1:
            return {**rec, "ok": False, "reason": "file modified after its verification receipt; rerun with full hash"}
        return {**rec, "ok": True, "reason": "size, pinned sha256 receipt and mtime agree"}
    except (OSError, ValueError, KeyError, TypeError) as e:
        return {**rec, "ok": False, "reason": f"cannot verify: {e!r}"[:300]}


def runtime_identity(paths=(), scripts=()):
    """Reproducibility record: git commit and dirty state, sha256 of runtime binaries and scripts."""
    def git(*args):
        try:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=20,
                                  creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return None
    out = {"git_commit": git("rev-parse", "HEAD"), "git_dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
           "files": {}}
    for p in [*paths, *scripts]:
        p = Path(p)
        try:
            out["files"][p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p)] = sha256_file(p)
        except OSError as e:
            out["files"][str(p)] = f"unreadable: {e!r}"[:200]
    return out


def tree_outcome(run, result_passed, model_negative_codes=(1,)):
    """Outcome of a harness or agent process from its exit code AND its result (None when no result file).

    pass needs exit 0 and a passing result; model_negative needs a failing result and an exit code the harness
    documents for "ran, task failed" (Test-HermesMultiFileTask.py: 1). Anything else, including a crash after an
    output file was written, a timeout, a cancellation or an exit code that contradicts the result, is 'error'."""
    rc = (run or {}).get("returncode")
    if not run or run.get("timed_out") or run.get("cancelled") or rc is None or result_passed is None:
        return "error"
    if result_passed:
        return "pass" if rc == 0 else "error"
    return "model_negative" if rc in model_negative_codes else "error"


def body_hash(body):
    """sha256 of the request's messages (and tools), canonical JSON: identifies the exact prompt."""
    keep = {k: body[k] for k in ("messages", "tools") if k in body}
    return hashlib.sha256(json.dumps(keep, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- supervision

class Supervision:
    def __init__(self, policy, sampler=None, telemetry_path=None, evaluate=rs.evaluate, interval_s=2.0,
                 on_tick=None, join_timeout_s=30.0):
        self.policy, self.sampler, self.evaluate = policy, sampler or rs.Sampler(), evaluate
        self.interval_s, self.on_tick, self.join_timeout_s = interval_s, on_tick, join_timeout_s
        self.first = self.sampler.sample()
        self.state = rs.State(started=self.first["time"], disk_write_bytes0=self.first.get("disk_write_bytes"))
        self.tel = open(telemetry_path, "a", encoding="utf-8") if telemetry_path else None
        self.cancel = threading.Event()
        self.abort_reasons = None
        self.owned = {}            # pid -> ownership record, for every process tree started through run_tree
        self.workers = []
        self.summ = {"samples": 0, "warnings": [], "min_available_gib": self.first.get("available_gib"),
                     "max_gpu_temp_c": self.first.get("gpu_temp_c")}
        self._last = 0.0
        self.close_report = None
        self._lock = threading.Lock()     # orders run_tree launches against close()
        self.closed = False
        self.process_workers = set()      # threads that own (or may launch) processes

    def check(self):
        """Raise SupervisorAbort if an abort was ever recorded. Call before starting any new unit of work."""
        if self.abort_reasons is not None:
            raise SupervisorAbort("supervisor abort (latched): " + "; ".join(self.abort_reasons))

    def tick(self, stage):
        self.check()
        now = time.monotonic()
        if now - self._last < self.interval_s:
            return
        self._last = now
        s = self.sampler.sample()
        d = self.evaluate(s, self.state, self.policy)
        self.summ["samples"] += 1
        if s.get("available_gib") is not None:
            cur = self.summ["min_available_gib"]
            self.summ["min_available_gib"] = s["available_gib"] if cur is None else min(cur, s["available_gib"])
        if s.get("gpu_temp_c") is not None:
            self.summ["max_gpu_temp_c"] = max(self.summ["max_gpu_temp_c"] or 0, s["gpu_temp_c"])
        if self.tel:
            self.tel.write(json.dumps({**s, "stage": stage, "level": d.level, "reasons": d.reasons}) + "\n")
            self.tel.flush()
        if d.level == "warn":
            self.summ["warnings"] += [r for r in d.reasons if r not in self.summ["warnings"]]
        if d.level == "abort":
            self.abort_reasons = list(d.reasons) or ["abort"]
            self.cancel.set()
            raise SupervisorAbort("supervisor abort: " + "; ".join(self.abort_reasons))
        if self.on_tick:
            self.on_tick()

    def run(self, stage, fn, owns_processes=False):
        """Run fn(cancel_event) in a worker while ticking. On any tick failure: cancel, join, re-raise.
        owns_processes=True declares a worker that launches or holds processes (run_tree marks it too); such a
        worker still alive at close() makes the cleanup unclean. HTTP-only workers may linger harmlessly."""
        self.check()
        box = {}

        def work():
            try:
                box["value"] = fn(self.cancel)
            except BaseException as e:  # noqa: BLE001 - handed to the supervising thread
                box["error"] = e
        th = threading.Thread(target=work, name=f"worker:{stage}", daemon=True)
        self.workers.append(th)
        if owns_processes:
            self.process_workers.add(th)
        th.start()
        try:
            while th.is_alive():
                self.tick(stage)
                th.join(0.25)
        except BaseException:
            self.cancel.set()
            th.join(self.join_timeout_s)
            raise
        if "error" in box:
            raise box["error"]
        return box["value"]

    def run_tree(self, cmd, log, timeout_s, cwd=ROOT, env=None):
        """Run cmd inside a kill-on-close Job Object; poll the cancel event and the timeout. Called from a worker."""
        result = {"timed_out": False, "cancelled": False, "returncode": None}
        self.process_workers.add(threading.current_thread())
        job = sandbox._job(TREE_JOB_MEMORY_MIB, TREE_JOB_MAX_PROCESSES)
        try:
            with self._lock:  # close() cannot run between the launch and the ownership record
                if self.closed or self.cancel.is_set():
                    raise RuntimeError("run cancelled or closed: process not launched")
                proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL,
                                        creationflags=sandbox.CREATE_SUSPENDED | subprocess.CREATE_NO_WINDOW)
                handle = sandbox._k32.OpenProcess(0x1F0FFF, False, proc.pid)
                try:
                    if not sandbox._k32.AssignProcessToJobObject(job, handle):
                        proc.kill()
                        raise OSError("AssignProcessToJobObject failed")
                finally:
                    sandbox._k32.CloseHandle(handle)
                root = psutil.Process(proc.pid)
                self.owned[proc.pid] = ownership.identity(root)
            sandbox._resume(proc.pid)
            deadline = time.monotonic() + timeout_s
            while proc.poll() is None:
                ownership.collect_descendants(root, self.owned)
                if time.monotonic() > deadline:
                    result["timed_out"] = True
                    break
                if self.cancel.is_set():
                    result["cancelled"] = True
                    break
                time.sleep(0.25)
            live = [r for r in self.owned.values() if ownership.still_ours(r) is not None]
            result["cleanup"] = ownership.terminate_owned(live) if live else None
            result["returncode"] = proc.poll()
        finally:
            sandbox._k32.CloseHandle(job)  # kill-on-close: anything left in the job ends here
        return result

    def owned_alive(self):
        return [r for r in self.owned.values() if ownership.live_or_unknown(r)]

    def close(self):
        """Cancel workers, join them, terminate every owned process still alive and report. Idempotent."""
        self.cancel.set()
        with self._lock:
            self.closed = True  # from here run_tree() launches nothing
        for th in self.workers:
            th.join(self.join_timeout_s)
        live = self.owned_alive()
        report = {"workers_alive": [th.name for th in self.workers if th.is_alive()],
                  "process_workers_alive": [th.name for th in self.workers
                                            if th.is_alive() and th in self.process_workers],
                  "terminated": ownership.terminate_owned(live) if live else None}
        report["owned_alive_after"] = [r["pid"] for r in self.owned_alive()]
        self.close_report = report
        if self.tel:
            self.tel.close()
            self.tel = None
        return report

    @property
    def cleanup_ok(self):
        """True when close() completed, no process this run started is alive and no process-owning worker is
        still running (an HTTP-only worker may linger: it can neither launch nor hold a process)."""
        r = self.close_report
        return r is not None and not r["owned_alive_after"] and not r["process_workers_alive"]

    def summary(self):
        end = self.sampler.sample()

        def delta(key):
            a, b = self.first.get(key), end.get(key)
            return None if a is None or b is None else round((b - a) / 2**30, 3)
        return {**{k: v for k, v in self.summ.items()}, "abort": self.abort_reasons,
                "system_write_gib": delta("disk_write_bytes"), "system_read_gib": delta("disk_read_bytes"),
                "close": self.close_report}


def available_gib():
    return psutil.virtual_memory().available / 2**30


# --------------------------------------------------------------------------- receipt directories

class ReceiptDirError(OSError):
    """No fresh receipt directory could be created. Raised before any lease or engine exists: callers refuse (exit 2)."""


def new_run_dir(parent, prefix, stamp_fn=None, max_attempts=100):
    """Create and return a fresh receipt directory parent/<prefix>-<stamp>, or <prefix>-<stamp>-<n> (n = 2, 3, ...)
    when that name is taken, e.g. by another run started in the same second.

    Each attempt is an exclusive mkdir (it fails if the directory exists, also across processes), so two runs never
    share or overwrite a receipt directory. The unsuffixed name is unchanged, so existing receipts, sorting by name
    and globs like qwen36-canary-* keep working. Raises ReceiptDirError when the parent cannot be created, a mkdir
    fails for another reason (permissions, disk) or max_attempts names are taken."""
    parent = Path(parent)
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ReceiptDirError(f"cannot create receipt parent {parent}: {e!r}"[:300]) from e
    base = f"{prefix}-{(stamp_fn or paths.stamp)()}"
    for n in range(1, max_attempts + 1):
        d = parent / (base if n == 1 else f"{base}-{n}")
        try:
            d.mkdir()
            return d
        except FileExistsError:
            continue
        except OSError as e:
            raise ReceiptDirError(f"cannot create receipt directory {d}: {e!r}"[:300]) from e
    raise ReceiptDirError(f"{max_attempts} receipt directories named {base}[-n] already exist under {parent}")


# --------------------------------------------------------------------------- cleanup evidence and the lease

def stop_and_verify_engine(engine, port, engines_fn=None, port_free_fn=None, alive_fn=None, wait_s=10.0, poll_s=0.5):
    """Stop `engine` and prove it is gone. Never raises for an ordinary exception; returns {"ok": bool, ...}.

    ok needs all of: engine.stop() returned a report without raising; no process in engine.owned is alive; no
    inference engine process runs on the machine (preflight proved none ran before, and the lease excludes others);
    the port is free. Missing evidence counts as failure."""
    if engine is None:
        return {"ok": True, "launched": False, "problems": []}
    engines_fn = engines_fn or engines_running
    port_free_fn = port_free_fn or port_free
    alive_fn = alive_fn or ownership.live_or_unknown
    rep = {"launched": True, "port": port, "stop": None, "stop_error": None}
    try:
        stop = engine.stop()
        rep["stop"] = stop
    except Exception as e:  # noqa: BLE001 - recorded; verification below still runs
        rep["stop_error"] = repr(e)[:300]
        stop = None
    deadline = time.monotonic() + wait_s
    while True:
        owned = list((getattr(engine, "owned", None) or {}).values())
        alive = [r for r in owned if alive_fn(r)]
        try:
            engines = engines_fn()
        except Exception as e:  # noqa: BLE001
            engines = [{"error": repr(e)[:200]}]
        try:
            free = port is not None and port_free_fn(port)
        except Exception as e:  # port state could not be proven
            free = False
            rep["port_check_error"] = repr(e)[:200]
        if (not alive and not engines and free) or time.monotonic() >= deadline:
            break
        time.sleep(poll_s)
    problems = []
    if rep["stop_error"]:
        problems.append(f"engine.stop() raised {rep['stop_error']}")
    elif not isinstance(stop, dict):
        problems.append("engine.stop() returned no report")
    elif stop.get("stop_command") not in (None, 0):
        problems.append(f"engine stop command failed: {stop['stop_command']}")
    if alive:
        problems.append(f"owned engine processes alive: {[r.get('pid') for r in alive]}")
    if engines:
        problems.append(f"inference engines running: {engines}")
    if not free:
        problems.append(f"port {port} not free")
    rep.update(owned_alive_after=alive, engines_after=engines, port_free_after=free, problems=problems,
               ok=not problems)
    return rep


def cleanup_verdict(sup, engine_cleanups):
    """Combine supervision close and per-engine cleanups. Any missing record is a failure."""
    problems = []
    if sup is not None:
        r = sup.close_report
        if r is None:
            problems.append("supervision close() did not complete")
        else:
            if r["owned_alive_after"]:
                problems.append(f"owned processes alive: {r['owned_alive_after']}")
            if r["process_workers_alive"]:
                problems.append(f"process-owning workers alive: {r['process_workers_alive']}")
    for i, c in enumerate(engine_cleanups):
        if not c or not c.get("ok"):
            problems.append(f"engine {i}: " + ("; ".join(c.get("problems") or []) if c else "no cleanup record"))
    return {"ok": not problems, "problems": problems}


def settle_lease(verdict, owner, rec, run_dir, sup=None, engines=(), path=None):
    """Release the lease on a clean verdict; otherwise keep it and write the durable recovery barrier."""
    if verdict["ok"]:
        try:
            released = lease.release(owner, path=path)
            release_error = None if released else "lease owner could not be confirmed"
        except (OSError, lease.LeaseBusy) as e:
            release_error = repr(e)[:300]
        if release_error is None:
            rec.update(cleanup=verdict, cleanup_ok=True, lease_released=True)
            return True
        rec["lease_release_error"] = release_error
        verdict = {"ok": False, "problems": [f"lease release failed: {release_error}"]}
    rec.update(cleanup=verdict, cleanup_ok=False, lease_released=False)
    procs = [r for r in (sup.owned.values() if sup is not None else [])]
    for e in engines:
        procs += list((getattr(e, "owned", None) or {}).values())
    try:
        marker = lease.require_recovery("cleanup not proven: " + "; ".join(verdict["problems"])[:500], run=run_dir,
                                        processes=procs, path=path)
        rec["recovery_barrier"] = marker["path"]
    except Exception as e:  # noqa: BLE001 - the lease is still kept; report loudly
        rec["recovery_barrier_error"] = repr(e)[:300]
        print(f"WARNING: could not write the recovery barrier: {e!r}; the lease is kept", file=sys.stderr)
    return False


def finish_run(verdict, owner, rec, run_dir, save, sup=None, engines=(), enrich=None, path=None):
    """Persist cleanup evidence before release, and settle a failed verdict before collecting telemetry."""
    clean = verdict["ok"]
    if clean:
        rec.update(cleanup=verdict, cleanup_ok=True, lease_released=None)
    else:
        settle_lease(verdict, owner, rec, run_dir, sup, engines, path)
    if enrich is not None:
        try:
            enrich()
        except (Exception, KeyboardInterrupt) as e:  # evidence collection can fail independently of cleanup
            rec["telemetry_error"] = repr(e)[:300]

    rec["exit_code"] = exit_code(rec["status"], clean)
    try:
        save()
    except (Exception, KeyboardInterrupt) as e:  # a missing receipt does not authorize lease release
        rec["receipt_error"] = repr(e)[:300]
        print(f"WARNING: could not write the run receipt: {rec['receipt_error']}", file=sys.stderr)
        if clean:
            verdict = {"ok": False, "problems": [f"receipt not written: {rec['receipt_error']}"]}
            settle_lease(verdict, owner, rec, run_dir, sup, engines, path)
        rec["exit_code"] = exit_code(rec["status"], False)
        return rec["exit_code"]

    if clean:
        settled = settle_lease(verdict, owner, rec, run_dir, sup, engines, path)
        rec["exit_code"] = exit_code(rec["status"], settled)
        try:
            save()
        except (Exception, KeyboardInterrupt) as e:  # the pre-release receipt remains as evidence
            print(f"WARNING: could not update the run receipt with lease settlement: {e!r}", file=sys.stderr)
    return rec["exit_code"]

