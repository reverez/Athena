"""Offline tests for recovery barrier visibility and guarded clearing (issue #7, Phase 0 P0-4).

Missing, corrupt and present barriers through `hermeslab status`, `session.start` and Clear-InferenceRecovery.py.
Temporary state, stub liveness/engine/port functions; the only real process is a short-lived python child this test
starts and ends. No engine, no inference, no hardware queries beyond what `status` normally reads.

    python -B scripts/Test-RecoveryVisibility.py
"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="hermeslab-recovery-test-")
os.environ["HERMESLAB_STATE"] = str(Path(TMP) / "state")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psutil  # noqa: E402

from hermeslab import __main__ as cli, lease, ownership, paths, recovery, session  # noqa: E402
import resource_supervisor as rs  # noqa: E402

assert str(paths.STATE).startswith(TMP), "tests must use temporary state"
paths.ensure_state()
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        failures.append(name)


spec = importlib.util.spec_from_file_location("clear_script", ROOT / "scripts" / "Clear-InferenceRecovery.py")
clear_script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clear_script)

QUIET = dict(engines_fn=lambda: [], port_free_fn=lambda p: True)
BARRIER = lease.recovery_path()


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


DEAD = exited_record("strata.exe")


def reset():
    for p in (BARRIER, paths.LEASE, paths.SESSION):
        if p.exists():
            p.unlink()


def capture(fn, *a):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = fn(*a)
    return code, buf.getvalue()


# Safety: this test must never launch a daemon or engine (it runs from worktrees). Any process start from the
# session module fails, and session.start stops at a sentinel right after the recovery check.
class NoLaunch(Exception):
    pass


def no_popen(*a, **k):
    raise AssertionError("test tried to launch a process through session.start")


session.subprocess = types.SimpleNamespace(Popen=no_popen, DETACHED_PROCESS=0, CREATE_NEW_PROCESS_GROUP=0,
                                           CREATE_NO_WINDOW=0, STDOUT=subprocess.STDOUT, DEVNULL=subprocess.DEVNULL)


def stop_after_recovery_check(model):
    raise NoLaunch(model)


session.registry = types.SimpleNamespace(resolve=stop_after_recovery_check, launchable=stop_after_recovery_check)

# `status` reads real sensors; keep it to what CI has (no GPU query) and to a quiet engine list
rs.gpu_reading = lambda: {"gpu_note": "stubbed in test"}
cli.engines_running = lambda: []
recovery_defaults = recovery._defaults
recovery._defaults = lambda a, e, p: recovery_defaults(a, e or (lambda: []), p or (lambda port: True))


def status_json():
    code, out = capture(cli.main, ["status", "--json"])
    rows = json.loads(out)
    return code, {r["check"]: r for r in rows}


def start_refusal():
    try:
        session.start("qwen-flash-next", wait=False)
    except Exception as e:  # noqa: BLE001 - RecoveryBlocked, or NoLaunch when the recovery check let it through
        return e
    return None


# ------------------------------------------------------------------ missing barrier
reset()
info = recovery.inspect(**QUIET)
check("missing: inspect reports absent", info == {"present": False, "path": str(BARRIER)}, info)
code, rows = status_json()
check("missing: status shows no barrier", rows["recovery barrier"]["ok"] is True
      and rows["recovery barrier"]["detail"] == "none", rows.get("recovery barrier"))
e = start_refusal()
check("missing: start passes the recovery check (stopped by the test sentinel, nothing launched)",
      isinstance(e, NoLaunch), repr(e))
check("missing: clear script reports nothing to do", capture(clear_script.main, [])[0] == 0)

# ------------------------------------------------------------------ present barrier
reset()
lease.require_recovery("cleanup not proven: engine 0: engine.stop() raised OSError('taskkill failed')",
                       run="state/sessions/20261206-040000-qwen-flash-next", processes=[DEAD])
info = recovery.inspect(**QUIET)
check("present: inspect shows reason, run, created, writer and recorded owners",
      info["present"] and not info["corrupt"] and "taskkill" in info["reason"] and info["run"].endswith("qwen-flash-next")
      and info["created"] and info["writers"] and info["writers"][0]["pid"] == os.getpid()
      and info["recorded_processes"] == [{"pid": DEAD["pid"], "name": "strata.exe", "alive": False}]
      and len(info["token"]) == 64 and info["clear_blockers"] == [], info)
code, rows = status_json()
row = rows["recovery barrier"]
check("present: status flags the barrier with reason, run, owners and the clear command",
      row["ok"] is False and "REQUIRED" in row["detail"] and "taskkill" in row["detail"]
      and "20261206-040000" in row["detail"] and f"{DEAD['pid']} strata.exe (gone)" in row["detail"]
      and "Clear-InferenceRecovery.py" in row["detail"] and row["recovery"]["run"], row)
code, out = capture(cli.main, ["status"])
check("present: status text says not ready and prints the steps",
      code == 1 and "ready to start: no" in out and f"--inspected {info['token']}" in out, out[-600:])
e = start_refusal()
check("present: start refuses with RecoveryRequired and explicit steps",
      isinstance(e, session.RecoveryBlocked) and isinstance(e, lease.RecoveryRequired)
      and "Clear-InferenceRecovery.py --clear --inspected" in str(e) and "taskkill" in str(e), repr(e))
check("present: start did not clear or touch the barrier", BARRIER.exists()
      and json.loads(BARRIER.read_text())["created"] == info["created"])
code, out = capture(cli.main, ["start", "--model", "qwen-flash-next"])
check("present: `hermeslab start` exits non-zero with the steps", code != 0 and "inspect" in out.lower()
      and "--inspected" in out, out[-400:])

code, out = capture(clear_script.main, [])
check("present: clear script without --clear only inspects (exit 1)", code == 1 and BARRIER.exists()
      and "--inspected" in out, out[-300:])
code, out = capture(clear_script.main, ["--clear"])
check("present: --clear without the inspection token is refused (exit 2)", code == 2 and BARRIER.exists(), out[-200:])
code, out = capture(clear_script.main, ["--clear", "--inspected", "2000-01-01T00:00:00+00:00"])
check("present: a wrong token is refused", code == 2 and BARRIER.exists() and "token" in out, out[-200:])

for name, kw, needle in (
        ("a running engine", dict(engines_fn=lambda: [{"pid": 9, "name": "strata.exe"}],
                                  port_free_fn=lambda p: True), "engine running"),
        ("a busy port", dict(engines_fn=lambda: [], port_free_fn=lambda p: False), "busy")):
    try:
        recovery.clear(info["token"], **kw)
        ok, why = False, "cleared"
    except recovery.ClearRefused as ex:
        ok, why = needle in str(ex) and BARRIER.exists(), str(ex)
    check(f"present: clear refused while {name}", ok, why)

# a live lease holder and a live session daemon block clearing
paths.write_json(paths.LEASE, {"purpose": "session:x", "owner": ownership.me(), "acquired": "now"})
paths.write_json(paths.SESSION, {"status": "stopped", "daemon": ownership.me(), "engine_processes": []})
try:
    recovery.clear(info["token"], **QUIET)
    ok, why = False, "cleared"
except recovery.ClearRefused as ex:
    ok, why = "lease held" in str(ex) and "session process alive" in str(ex), str(ex)
check("present: clear refused while a live lease holder or session process exists", ok, why)
paths.LEASE.unlink()
paths.SESSION.unlink()

# a recorded owner that is really alive blocks; once it is gone, clear succeeds and keeps the record
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=subprocess.CREATE_NO_WINDOW)
try:
    lease.require_recovery("survivor", run="r2", processes=[ownership.identity(psutil.Process(child.pid))])
    changed = recovery.inspect(**QUIET)
    check("new recovery evidence invalidates the previous inspection token",
          changed["token"] != info["token"])
    try:
        recovery.clear(changed["token"], **QUIET)
        ok, why = False, "cleared"
    except recovery.ClearRefused as ex:
        ok, why = f"pid {child.pid}" in str(ex), str(ex)
    check("present: clear refused while a recorded owner is alive", ok, why)
    check("present: status marks the live recorded owner ALIVE",
          f"{child.pid} python.exe (ALIVE)" in recovery.summary(recovery.inspect(**QUIET)))
finally:
    child.kill()
    child.wait(10)
cleared = recovery.clear(changed["token"], **QUIET)
kept = [p for p in paths.STATE.iterdir() if p.name.startswith("recovery-cleared-")]
check("present: clear succeeds after proof and keeps the record as evidence",
      cleared and cleared.get("cleared") and not BARRIER.exists() and kept and len(cleared["events"]) == 2, cleared)

# ------------------------------------------------------------------ corrupt barrier
reset()
BARRIER.write_text("{not json", encoding="utf-8")
info = recovery.inspect(**QUIET)
check("corrupt: inspect still reports the barrier, as unreadable, with a warning",
      info["present"] and info["corrupt"] and info["clear_blockers"] and info["warnings"], info)


def raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    except Exception:  # noqa: BLE001
        return False
    return False


OTHER = exited_record("someone-else.exe")
check("corrupt: acquire still refuses (fail closed)",
      raises(lambda: lease.acquire("x", owner=OTHER), lease.RecoveryRequired))
code, rows = status_json()
check("corrupt: status flags it as unreadable", rows["recovery barrier"]["ok"] is False
      and "unreadable" in rows["recovery barrier"]["detail"], rows.get("recovery barrier"))
e = start_refusal()
check("corrupt: start refuses with manual inspection steps",
      isinstance(e, session.RecoveryBlocked) and "unreadable" in str(e) and "Task Manager" in str(e), repr(e))
check("corrupt: clear with a wrong token is refused", raises(lambda: recovery.clear("x", **QUIET), recovery.ClearRefused)
      and BARRIER.exists())
try:
    recovery.clear(info["token"], engines_fn=lambda: [{"pid": 9, "name": "strata.exe"}],
                   port_free_fn=lambda p: True)
    ok = False
except recovery.ClearRefused:
    ok = BARRIER.exists()
check("corrupt: clear refused while an engine runs", ok)
check("corrupt: clear preserves the original bytes for manual inspection",
      raises(lambda: recovery.clear(info["token"], **QUIET), recovery.ClearRefused)
      and BARRIER.read_text(encoding="utf-8") == "{not json")

reset()
paths.write_json(paths.LEASE, {"purpose": "stale", "owner": DEAD, "acquired": "then", "ports": [19123]})
stale = recovery.inspect(**QUIET)
check("stale authority shows recovery and blocks start", stale["present"] and not stale["corrupt"]
      and isinstance(start_refusal(), session.RecoveryBlocked), stale)
lease.require_recovery("new barrier")
check("authority refuses a clear if the guarded record changed after inspection",
      raises(lambda: lease.clear_recovery(inspected=stale["token"], **QUIET), RuntimeError)
      and BARRIER.exists())

print()
print(f"{len(failures)} FAILED: {failures}" if failures else "ALL PASSED")
sys.exit(1 if failures else 0)
