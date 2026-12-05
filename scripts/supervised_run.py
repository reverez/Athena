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
"""
import hashlib
import json
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil

import resource_supervisor as rs
from hermeslab import ownership, sandbox

ROOT = Path(__file__).resolve().parents[1]

# Exit codes. 1 is "ran correctly, but the model failed at least one expected behaviour": a result, not a crash.
EXIT_OK, EXIT_MODEL_NEGATIVE, EXIT_REFUSED, EXIT_FAILED, EXIT_ABORTED = 0, 1, 2, 3, 4
STATUS_EXIT = {"completed": EXIT_OK, "completed_model_negative": EXIT_MODEL_NEGATIVE, "refused": EXIT_REFUSED,
               "failed": EXIT_FAILED, "partial": EXIT_FAILED, "aborted": EXIT_ABORTED}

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
    if not cleanup_ok and status != "aborted":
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

    def run(self, stage, fn):
        """Run fn(cancel_event) in a worker while ticking. On any tick failure: cancel, join, re-raise."""
        self.check()
        box = {}

        def work():
            try:
                box["value"] = fn(self.cancel)
            except BaseException as e:  # noqa: BLE001 - handed to the supervising thread
                box["error"] = e
        th = threading.Thread(target=work, name=f"worker:{stage}", daemon=True)
        self.workers.append(th)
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
        job = sandbox._job(TREE_JOB_MEMORY_MIB, TREE_JOB_MAX_PROCESSES)
        try:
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
        return [r for r in self.owned.values() if ownership.still_ours(r) is not None]

    def close(self):
        """Cancel workers, join them, terminate every owned process still alive and report. Idempotent."""
        self.cancel.set()
        for th in self.workers:
            th.join(self.join_timeout_s)
        live = self.owned_alive()
        report = {"workers_alive": [th.name for th in self.workers if th.is_alive()],
                  "terminated": ownership.terminate_owned(live) if live else None}
        report["owned_alive_after"] = [r["pid"] for r in self.owned_alive()]
        self.close_report = report
        if self.tel:
            self.tel.close()
            self.tel = None
        return report

    @property
    def cleanup_ok(self):
        """True when no process this run started is still alive (worker threads holding no process may linger)."""
        return self.close_report is not None and not self.close_report["owned_alive_after"]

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

