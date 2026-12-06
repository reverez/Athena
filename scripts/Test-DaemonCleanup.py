"""Offline failure-path tests for the session daemon's shutdown (issue #5, Phase 0 P0-2).

The daemon must release the inference lease only after it has proven its cleanup and written its receipt. A stop
exception, a missing stop report, a surviving owned process, a running engine, a busy port or a missing receipt keeps
the lease and writes the durable recovery barrier, and the barrier is written before any fallible receipt or
telemetry work. Telemetry failures are recorded, never a bypass. Supervisor aborts and cancellation still run the
verified cleanup and report the real outcome.

Stub engines, a fake sampler and temporary state only: no engine, no inference, no hardware queries, no fault
injection on the live host. The only real process is a short-lived python child this test starts and ends itself.

    python -B scripts/Test-DaemonCleanup.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

TMP = tempfile.mkdtemp(prefix="hermeslab-daemon-cleanup-test-")
os.environ["HERMESLAB_STATE"] = str(Path(TMP) / "state")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psutil  # noqa: E402

from hermeslab import activity, daemon, lease, ownership, paths  # noqa: E402
from hermeslab.engine import Engine  # noqa: E402
import resource_supervisor as rs  # noqa: E402
import supervised_run as sr  # noqa: E402

assert str(paths.STATE).startswith(TMP), "tests must use temporary state"
paths.ensure_state()
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        failures.append(name)


def exited_record(name):
    """An ownership record for a throwaway child that has already exited: a real pid and create time that can never
    match a live process again (Windows may reuse the pid, never with the same create time). Never a system pid."""
    # The child blocks on stdin until its create time has been read, so it cannot exit first (that raced).
    child = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        rec = {"pid": child.pid, "create_time": psutil.Process(child.pid).create_time(), "name": name}
    finally:
        child.stdin.close()
        child.wait(30)
    return rec



def raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    except Exception:  # noqa: BLE001
        return False
    return False


ME = ownership.me()
OTHER = exited_record("someone-else.exe")
QUIET = dict(engines_fn=lambda: [], port_free_fn=lambda p: True, wait_s=0)


def quiet_cleanup(engine, port):
    """The real contract on a quiet machine: no engine running, port free."""
    return sr.stop_and_verify_engine(engine, port, **QUIET)


class StubEngine:
    """Stands in for hermeslab.engine.Engine: launched unless told otherwise; stop() configurable."""

    def __init__(self, stop=lambda: {"terminated": []}, owned=None, launched=True):
        self._stop, self.owned = stop, dict(owned or {})
        self.launcher = object() if launched else None
        self.stop_calls = 0

    def stop(self):
        self.stop_calls += 1
        return self._stop()


def boom():
    raise OSError("taskkill failed")


def run_shutdown(name, eng, cleanup_fn=quiet_cleanup, receipt_fails=False):
    d = Path(TMP) / name
    d.mkdir(parents=True)
    lp = d / "lease.json"
    lease.acquire(f"test:{name}", path=lp)
    seen = {}

    def write_receipt(outcome):
        seen["barrier_before_receipt"] = lease.recovery_path(lp).exists()
        seen["lease_at_receipt"] = lp.exists()
        if receipt_fails:
            raise OSError("disk full")
        (d / "receipt.json").write_text(json.dumps(outcome, default=str), encoding="utf-8")

    out = daemon.shutdown(eng, 1, ME, d, write_receipt, cleanup_fn=cleanup_fn, path=lp)
    return out, d, lp, seen


def kept_with_barrier(out, lp):
    return (out["cleanup_ok"] is False and out["lease_released"] is False and lp.exists()
            and lease.recovery_required(lp) is not None and out["recovery_required"] is True)


# ------------------------------------------------------------------ shutdown(): the contract, unit level
out, d, lp, seen = run_shutdown("clean", StubEngine())
check("clean stop: lease released after the receipt, no barrier",
      out["cleanup_ok"] and out["lease_released"] is True and not lp.exists() and lease.recovery_required(lp) is None
      and seen["lease_at_receipt"] and out["receipt_written"] and not out["recovery_required"], out)

with patch.object(lease, "release", side_effect=PermissionError("sharing violation")):
    out, d, lp, _ = run_shutdown("release-denied", StubEngine())
check("release exception is recorded, with the lease kept and a recovery barrier",
      kept_with_barrier(out, lp) and "sharing violation" in out["lease_release_error"], out)

with patch.object(lease, "release", return_value=False):
    out, d, lp, _ = run_shutdown("release-unconfirmed", StubEngine())
check("an unconfirmed release is a failure with a recovery barrier",
      kept_with_barrier(out, lp) and "could not be confirmed" in out["lease_release_error"], out)

out, d, lp, seen = run_shutdown("stop-raises", StubEngine(stop=boom))
check("stop exception: lease kept, barrier written", kept_with_barrier(out, lp), out)
check("stop exception: barrier exists before the receipt is written", seen["barrier_before_receipt"], seen)
check("stop exception: receipt still written and records the failure",
      json.loads((d / "receipt.json").read_text())["cleanup_ok"] is False)
check("stop exception: a later acquire is refused with RecoveryRequired",
      raises(lambda: lease.acquire("next", owner=OTHER, path=lp), lease.RecoveryRequired))
lp.unlink()  # even with the lease gone (daemon exited), the barrier blocks
check("stop exception: barrier still blocks after the lease file is gone",
      raises(lambda: lease.acquire("next", owner=OTHER, path=lp), lease.RecoveryRequired))

out, d, lp, seen = run_shutdown("no-report", StubEngine(stop=lambda: None))
check("missing stop report: lease kept, barrier written", kept_with_barrier(out, lp), out)

out, d, lp, seen = run_shutdown("busy-port", StubEngine(), cleanup_fn=lambda e, p: sr.stop_and_verify_engine(
    e, p, engines_fn=lambda: [], port_free_fn=lambda p: False, wait_s=0))
check("busy port: lease kept, barrier written", kept_with_barrier(out, lp)
      and any("port" in x for x in out["cleanup"]["problems"]), out)

out, d, lp, seen = run_shutdown("engine-running", StubEngine(), cleanup_fn=lambda e, p: sr.stop_and_verify_engine(
    e, p, engines_fn=lambda: [{"pid": 7, "name": "strata.exe"}], port_free_fn=lambda p: True, wait_s=0))
check("an inference engine still running: lease kept, barrier written", kept_with_barrier(out, lp), out)

out, d, lp, seen = run_shutdown("check-raises", StubEngine(), cleanup_fn=lambda e, p: boom())
check("the cleanup check itself raises: fail closed, never skipped", kept_with_barrier(out, lp)
      and "cleanup check raised" in out["cleanup"]["problems"][0], out)

out, d, lp, seen = run_shutdown("receipt-fails", StubEngine(), receipt_fails=True)
check("receipt write fails after a clean stop: lease kept, barrier written",
      kept_with_barrier(out, lp) and out["receipt_written"] is False
      and "receipt not written" in out["cleanup"]["problems"][0], out)

out, d, lp, seen = run_shutdown("receipt-fails-dirty", StubEngine(stop=boom), receipt_fails=True)
check("receipt write fails after a failed stop: lease kept, barrier already written, no exception",
      kept_with_barrier(out, lp) and seen["barrier_before_receipt"] and out["receipt_written"] is False, out)

# Both barrier locations are denied. Settlement still retains the lease.
d = Path(TMP) / "barrier-unwritable"
d.mkdir()
lp = d / "lease.json"
lease.acquire("test:barrier", path=lp)
try:
    with patch.object(lease, "_atomic_write", side_effect=PermissionError("barrier locations denied")):
        out = daemon.shutdown(StubEngine(stop=boom), 1, ME, d, lambda o: None, cleanup_fn=quiet_cleanup, path=lp)
    ok = (out["lease_released"] is False and lp.exists() and "recovery_barrier_error" in out
          and out["recovery_required"] is True)
except Exception as e:  # noqa: BLE001
    ok, out = False, repr(e)
check("both barrier writes fail: lease kept and write errors recorded", ok, out)

eng = StubEngine(stop=boom, launched=False)
out, d, lp, seen = run_shutdown("not-launched", eng, cleanup_fn=lambda e, p: sr.stop_and_verify_engine(e, p, **QUIET))
check("an engine object that never launched: verified as not launched, lease released, stop() not called",
      out["cleanup_ok"] and out["lease_released"] is True and eng.stop_calls == 0
      and out["cleanup_detail"].get("launched") is False, out)

# a real owned process that survives stop(): the survivor is detected and recorded in the barrier
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=subprocess.CREATE_NO_WINDOW)
try:
    rec = ownership.identity(psutil.Process(child.pid))
    out, d, lp, seen = run_shutdown("survivor", StubEngine(owned={child.pid: rec}))
    marker = lease.recovery_required(lp)
    check("surviving owned process: lease kept, barrier records it",
          kept_with_barrier(out, lp) and any(r.get("pid") == child.pid for r in marker.get("processes", [])), out)
    lease.release(path=lp)
    check("clear_recovery refuses while the recorded survivor lives",
          raises(lambda: lease.clear_recovery(path=lp, engines_fn=lambda: []), RuntimeError))
finally:
    child.kill()
    child.wait(10)
check("clear_recovery succeeds once the survivor is gone and keeps the record",
      lease.clear_recovery(path=lp, engines_fn=lambda: [], port_free_fn=lambda p: True) is not None
      and lease.recovery_required(lp) is None
      and any(p.name.startswith("recovery-cleared-") for p in d.iterdir()))

# hermeslab.engine.Engine.stop() must not raise when start() refused before launching (it used to: _stop_cmd unset)
e = Engine("stub", {"engine": "inferssd"}, 4096, 1)
try:
    rep = e.stop()
    ok = isinstance(rep, dict) and rep.get("stop_command") is None
except Exception as ex:  # noqa: BLE001
    ok, rep = False, repr(ex)
check("Engine.stop() on an engine that never started returns a report", ok, rep)


u = Path(TMP) / "unique"
a1, a2, a3 = (daemon.unique_dir(u, "20261206-000000-stub") for _ in range(3))
check("receipt directories stamped in the same second never collide",
      len({a1, a2, a3}) == 3 and all(x.is_dir() for x in (a1, a2, a3)), (a1, a2, a3))


# ------------------------------------------------------------------ daemon.main(): end to end with stubs
class FakeSampler:
    fail_after = None  # raise from the n-th sample on (telemetry failure)
    UNAVAILABLE = rs.Sampler.UNAVAILABLE

    def __init__(self):
        self.n = 0

    def sample(self):
        self.n += 1
        if FakeSampler.fail_after is not None and self.n > FakeSampler.fail_after:
            raise OSError("PDH counter vanished")
        return {"time": time.monotonic(), "available_gib": 20.0, "disk_write_bytes": 0, "disk_read_bytes": 0}


class FakeMeter:
    def read(self, pids):
        return {}


class MainEngine(StubEngine):
    stop_fn = staticmethod(lambda: {"terminated": []})

    def __init__(self, *a, **k):
        super().__init__(stop=MainEngine.stop_fn)
        self.launcher = None

    def start(self, tick=None, timeout=0):
        self.launcher = object()
        return "stub-model"


SPEC = {"engine": "inferssd", "default_context": 4096, "contexts": [4096], "min_free_gib": 0}
daemon.registry.launchable = lambda model: SPEC
daemon.Engine = MainEngine
rs.Sampler = FakeSampler
rs.EngineMeter = FakeMeter
rs.top_writers = lambda *a, **k: {}
daemon.stop_and_verify_engine = quiet_cleanup  # never probe real engines or ports from a test
real_write_atomic = rs.write_atomic


def run_main(serve, stop=lambda: {"terminated": []}, sample_fail_after=None, receipt_fails=False, keep_barrier=False):
    for p in (paths.LEASE, paths.SESSION) + (() if keep_barrier else (lease.recovery_path(),)):
        if p.exists():
            p.unlink()
    MainEngine.stop_fn = staticmethod(stop)
    FakeSampler.fail_after = sample_fail_after
    daemon.serve = lambda *a, **k: serve()

    def write_atomic(path, obj):
        if receipt_fails and path.name == "receipt.json":
            raise OSError("disk full")
        real_write_atomic(path, obj)

    rs.write_atomic = write_atomic
    with patch.object(psutil, "virtual_memory", return_value=SimpleNamespace(available=20 * 2**30)):
        code = daemon.main(["--model", "stub", "--port", "18999"])
    rs.write_atomic = real_write_atomic
    s = paths.read_json(paths.SESSION)
    receipt = paths.read_json(Path(s["receipt_dir"]) / "receipt.json")
    return code, s, receipt


code, s, r = run_main(lambda: "stop requested")
check("main clean: exit 0, lease released, session stopped with cleanup_ok",
      code == 0 and not paths.LEASE.exists() and s["status"] == "stopped" and s["cleanup_ok"] is True
      and s["lease_released"] is None and s["recovery_required"] is False
      and r["lease_released"] is True and r["cleanup_ok"] is True, (code, s))

successor = {"status": "ready", "daemon": OTHER, "receipt_dir": "successor"}
real_release = lease.release


def release_to_successor(*args, **kwargs):
    released = real_release(*args, **kwargs)
    paths.write_json(paths.SESSION, successor)
    activity.request_stop(successor)
    return released


with patch.object(lease, "release", side_effect=release_to_successor):
    code, s, _ = run_main(lambda: "stop requested")
check("old daemon leaves successor state and stop marker intact after handoff",
      code == 0 and s == successor and activity.stop_requested(successor), (code, s))

paths.write_json(paths.SESSION, successor)
lease.acquire("test:owner")
with patch.object(lease, "acquire", side_effect=lease.LeaseBusy({"purpose": "test:owner"})):
    code = daemon.main(["--model", "stub", "--port", "18999"])
check("daemon refused by lease leaves the active owner's state and stop marker intact",
      code == 2 and paths.read_json(paths.SESSION) == successor and activity.stop_requested(successor))

code, s, r = run_main(lambda: "stop requested", stop=boom)
check("main stop exception: exit 3, lease kept, barrier, session reports it",
      code == daemon.EXIT_CLEANUP_NOT_PROVEN and paths.LEASE.exists() and lease.recovery_required() is not None
      and s["cleanup_ok"] is False and s["lease_released"] is False and s["recovery_required"] is True
      and r["cleanup_ok"] is False and r["reason"] == "stop requested", (code, s))


def mark_starting(path, obj):
    paths.write_json(path, obj)
    if obj["status"] == "starting":
        activity.request_stop(obj)


def unexpected_serve():
    raise AssertionError("cancelled startup must not begin serving")


with patch.object(daemon, "write_json", side_effect=mark_starting), patch.object(MainEngine, "start") as start:
    code, s, r = run_main(unexpected_serve)
check("a stop requested before launch never starts an engine and releases the lease",
      code == 0 and not start.called and r["cleanup"]["launched"] is False and r["lease_released"] is True
      and s["status"] == "stopped" and s["ready_at"] is None and r["reason"] == "stop requested"
      and not activity.stop_requested(s), (code, s))


def request_during_start(engine, tick):
    engine.launcher = object()
    tick("launch")
    activity.request_stop(paths.read_json(paths.SESSION))
    tick("launch")
    raise AssertionError("the next readiness poll must observe the stop request")


with patch.object(MainEngine, "start", autospec=True, side_effect=request_during_start):
    code, s, r = run_main(unexpected_serve)
check("a stop during readiness runs verified cleanup and releases the lease",
      code == 0 and s["ready_at"] is None and r["reason"] == "stop requested" and r["cleanup"]["launched"]
      and r["cleanup_ok"] and r["lease_released"] is True and not paths.LEASE.exists(), (code, s))

with patch.object(MainEngine, "start", autospec=True, side_effect=request_during_start):
    code, s, r = run_main(unexpected_serve, stop=boom)
check("a stop during readiness with a failed cleanup keeps the lease and recovery barrier",
      code == daemon.EXIT_CLEANUP_NOT_PROVEN and s["ready_at"] is None and r["reason"] == "stop requested"
      and kept_with_barrier(r, paths.LEASE), (code, s))


def stop_before_ready(engine, tick):
    engine.launcher = object()
    tick("launch")
    activity.request_stop(paths.read_json(paths.SESSION))
    return "stub-model"


with patch.object(MainEngine, "start", autospec=True, side_effect=stop_before_ready):
    code, s, r = run_main(unexpected_serve)
check("a stop during the final readiness probe never publishes ready",
      code == 0 and r["reason"] == "stop requested" and s["ready_at"] is None and r["cleanup_ok"], (code, s))


past_old_stop = []


def delayed_old_stop(engine, tick):
    engine.launcher = object()
    current = paths.read_json(paths.SESSION)
    previous = {**current, "receipt_dir": "previous"}
    activity.request_stop(previous)
    activity.request_stop({**current, "daemon": OTHER})
    tick("launch")  # Neither half of the session key is sufficient.
    past_old_stop.append(True)
    activity.request_stop(current)
    activity.request_stop(previous)
    tick("launch")
    raise AssertionError("the delayed older stop must not overwrite this daemon's request")


with patch.object(MainEngine, "start", autospec=True, side_effect=delayed_old_stop):
    code, s, r = run_main(unexpected_serve)
check("a delayed old stop cannot overwrite the current stop or be cleared by the current daemon",
      code == 0 and past_old_stop and r["reason"] == "stop requested" and r["cleanup"]["launched"]
      and activity.stop_requested({**s, "receipt_dir": "previous"}) and not activity.stop_requested(s), (code, s))

with patch.object(daemon, "write_json", side_effect=mark_starting), patch.object(
    rs, "evaluate", return_value=rs.Decision("abort", ["stub emergency"])
):
    code, s, r = run_main(unexpected_serve)
check("a startup supervisor abort takes precedence over a matching stop request",
      code == 1 and r["reason"] == "supervisor abort: stub emergency" and r["cleanup_ok"]
      and r["abort"] == ["stub emergency"] and r["lease_released"] is True, (code, s))


def abort():
    raise RuntimeError("supervisor abort: available RAM 1.5 GiB < 2.0")


code, s, r = run_main(abort)
check("main supervisor abort: reason preserved, cleanup still verified, lease released when clean",
      code == 1 and r["reason"].startswith("supervisor abort") and r["cleanup_ok"] is True
      and not paths.LEASE.exists(), (code, s))

code, s, r = run_main(abort, stop=boom)
check("main supervisor abort with a failed stop: abort reason kept, lease kept, barrier",
      code == daemon.EXIT_CLEANUP_NOT_PROVEN and r["reason"].startswith("supervisor abort")
      and paths.LEASE.exists() and lease.recovery_required() is not None, (code, s))


def interrupt():
    raise KeyboardInterrupt


code, s, r = run_main(interrupt)
check("main cancellation (KeyboardInterrupt): verified cleanup runs, reported as cancelled",
      code == 130 and r["reason"].startswith("cancelled") and r["cleanup_ok"] is True
      and not paths.LEASE.exists(), (code, s))

code, s, r = run_main(lambda: "stop requested", sample_fail_after=1)
check("main telemetry failure at shutdown: recorded in the receipt, not a bypass and not a false barrier",
      code == 0 and r["cleanup_ok"] is True and any(x.startswith("io:") for x in r["telemetry_errors"])
      and not paths.LEASE.exists() and lease.recovery_required() is None, (code, r))

code, s, r = run_main(lambda: "stop requested", receipt_fails=True)
check("main receipt write fails: exit 3, lease kept, barrier, session reports the receipt error",
      code == daemon.EXIT_CLEANUP_NOT_PROVEN and r is None and paths.LEASE.exists()
      and lease.recovery_required() is not None and "disk full" in (s.get("receipt_error") or ""), (code, s))

code = daemon.main(["--model", "stub", "--port", "18999"])
check("main refuses to start while the barrier exists (exit 2, nothing launched)",
      code == 2 and paths.read_json(paths.SESSION) == s, (code, s))

print()
print(f"{len(failures)} FAILED: {failures}" if failures else "ALL PASSED")
sys.exit(1 if failures else 0)
