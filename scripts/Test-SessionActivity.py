"""Offline regression tests for session activity and idle shutdown (P0 2026-12-06: active interactive Hermes
sessions were stopped as "idle for 20.0 min"). Accelerated timeouts, a fake engine, a stub HTTP endpoint and a
fake Hermes; temporary state only. No engine, no inference, no hardware queries.

    python -B scripts/Test-SessionActivity.py
"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

TMP = tempfile.mkdtemp(prefix="hermeslab-activity-test-")
os.environ["HERMESLAB_STATE"] = str(Path(TMP) / "state")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hermeslab import activity, daemon, hermes, lease, ownership, paths, session  # noqa: E402

assert str(paths.STATE).startswith(TMP), "tests must use temporary state"
paths.ensure_state()
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        failures.append(name)


IDLE = 1.0       # accelerated idle timeout (s); production default is 20 min
activity.HEARTBEAT_S = 0.2
activity.CHECK_S = 0.1

ME = ownership.me()
SESSION_STATE = {"status": "ready", "model": "qwen-flash-next", "model_id": "stub-model", "port": 0,
                 "context": 65536, "daemon": ME, "receipt_dir": str(Path(TMP) / "sessions" / "s1")}


def publish_ready(**kw):
    paths.write_json(paths.SESSION, {**SESSION_STATE, **kw})


def clear_clients():
    for p in activity.CLIENTS.glob("*.json") if activity.CLIENTS.exists() else []:
        p.unlink()


# ------------------------------------------------------------------ pure decision
d = activity.idle_decision(1000, 60, activity_mtime=900, engine_last_busy=990)
check("recent engine work keeps the session although session.activity is old", not d["stop"]
      and d["source"] == "engine busy", d)
d = activity.idle_decision(1000, 60, activity_mtime=900, engine_last_busy=930)
check("genuinely idle (all sources older than the timeout) stops", d["stop"] and "idle for" in d["reason"], d)
d = activity.idle_decision(1000, 60, 900, None, [{"id": "r", "in_request": True, "deadline": 1100}])
check("a request in flight holds the session", not d["stop"] and d["holds"] == ["r"], d)
d = activity.idle_decision(1000, 60, 900, None, [{"id": "r", "in_request": True, "deadline": 950}])
check("a request past its own deadline no longer holds", d["stop"], d)
d = activity.idle_decision(1000, 60, 900, None, [{"id": "i", "kind": "interactive", "last_activity": 980}])
check("interactive client progress counts as activity", not d["stop"] and "interactive" in d["source"], d)
d = activity.idle_decision(1000, 60, 900, None, [{"id": "i", "kind": "interactive", "last_activity": 900}])
check("an attached but idle interactive client does not hold the session", d["stop"], d)

# ------------------------------------------------------------------ engine busy signal
ea = activity.EngineActivity()
ea.observe(10.0, 100.0)
ea.observe(10.0, 102.0)
check("0 MiB/s is not busy", ea.last_busy is None and ea.rate_mib_s == 0, vars(ea))
ea.observe(11.0, 104.0)  # 1 GiB in 2 s = 512 MiB/s
check("512 MiB/s is busy", ea.last_busy == 104.0, vars(ea))
ea.observe(0.5, 106.0)
check("a counter reset is not negative and not busy", ea.rate_mib_s == 0 and ea.last_busy == 104.0, vars(ea))

# ------------------------------------------------------------------ client records
clear_clients()
activity.CLIENTS.mkdir(parents=True, exist_ok=True)
key = activity.session_key(SESSION_STATE)
now = time.time()
dead = {"pid": 999999, "create_time": 1.0, "name": "python.exe"}
paths.write_json(activity.CLIENTS / "dead.json", {"id": "dead", "session": key, "owner": dead, "heartbeat": now})
paths.write_json(activity.CLIENTS / "other.json", {"id": "other", "owner": ME, "heartbeat": now,
                                                   "session": {"daemon": ME, "receipt_dir": "old-session"}})
paths.write_json(activity.CLIENTS / "stale.json", {"id": "stale", "session": key, "owner": ME, "heartbeat": now - 999})
paths.write_json(activity.CLIENTS / "a.json", {"id": "a", "session": key, "owner": ME, "heartbeat": now})
paths.write_json(activity.CLIENTS / "b.json", {"id": "b", "session": key, "owner": ME, "heartbeat": now})
live = activity.live_clients(SESSION_STATE, now=now, stale_s=5)
names = sorted(p.stem for p in activity.CLIENTS.glob("*.json"))
check("multiple live clients are all counted", sorted(c["id"] for c in live) == ["a", "b"], live)
check("dead-owner and other-session records are deleted, a stale-but-owned one is kept",
      names == ["a", "b", "stale"], names)
clear_clients()

# ------------------------------------------------------------------ Client lifecycle
publish_ready()
probe_calls = []
c = activity.Client(SESSION_STATE, "interactive", probe=lambda: (probe_calls.append(1), True)[1]).start()
rec0 = json.loads(c.path.read_text())
time.sleep(0.7)
rec1 = json.loads(c.path.read_text())
check("heartbeat refreshes the record and probe progress updates last_activity",
      rec1["heartbeat"] > rec0["heartbeat"] and rec1["last_activity"] > rec0["last_activity"] and probe_calls, rec1)
c.stop()
check("stopping the client removes its record", not c.path.exists())

with activity.Client(SESSION_STATE, "interactive") as c:
    heartbeat = paths.read_json(c.path)["heartbeat"]
    writes = []

    def sharing_violation(path, record):
        writes.append(path)
        if len(writes) <= 4:
            raise PermissionError(13, "sharing violation")
        paths.write_json(path, record)

    with patch.object(activity, "write_json", sharing_violation):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and paths.read_json(c.path, {}).get("heartbeat", 0) <= heartbeat:
            time.sleep(0.02)
    check("heartbeat survives an entire failed write and retries on the next check",
          len(writes) > 4 and paths.read_json(c.path)["heartbeat"] > heartbeat)

    real_unlink = Path.unlink
    refused = []

    def transient_unlink(path, *args, **kwargs):
        if path == c.path and not refused:
            refused.append(path)
            raise PermissionError(13, "sharing violation")
        return real_unlink(path, *args, **kwargs)

    with patch.object(Path, "unlink", transient_unlink):
        c.stop()
    check("client stop retries unlink after a sharing violation", refused and not c.path.exists())

publish_ready()
lost = []
c = activity.Client(SESSION_STATE, "interactive", on_lost=lambda s: lost.append(s)).start()
paths.write_json(paths.SESSION, {**SESSION_STATE, "status": "stopped", "reason": "idle for 20.0 min"})
time.sleep(0.5)
check("session loss is detected promptly: heartbeats stop, record removed, on_lost called once",
      len(lost) == 1 and lost[0]["status"] == "stopped" and not c.path.exists(), lost)
c.stop()

# client process killed without cleanup -> its record goes stale and is deleted by the daemon side
publish_ready()
code = ("import os, sys, time; sys.path.insert(0, sys.argv[1]); from hermeslab import activity, session; "
        "activity.HEARTBEAT_S = 0.2; activity.CHECK_S = 0.1; "
        "c = activity.Client(session.current(), 'interactive').start(); print('up', flush=True); time.sleep(60)")
child = subprocess.Popen([sys.executable, "-c", code, str(ROOT)], stdout=subprocess.PIPE, text=True,
                         env=dict(os.environ))
child.stdout.readline()
check("a running client process is live", len(activity.live_clients(SESSION_STATE)) == 1)
child.kill()
child.wait()
time.sleep(0.2)
left = activity.live_clients(SESSION_STATE)
check("a killed client's record is removed, no stale record left", not left and not list(activity.CLIENTS.glob("*.json")),
      list(activity.CLIENTS.glob("*.json")))

# ------------------------------------------------------------------ daemon serve loop
class FakeEngine:
    def _track(self):
        pass

    def engine_alive(self):
        return True

    def healthy(self):
        return True


def run_serve(busy_until=0.0, abort_after=None, max_lifetime_s=60, before=None, stale_s=None, busy_from=0.0,
              fresh_activity=False, meter_broken=False, meter_grace_s=30, on_publish=None):
    """Run daemon.serve with a fake engine whose read counter grows while busy. Returns (reason, seconds)."""
    publish_ready()
    activity.clear_stop(SESSION_STATE)
    paths.SESSION_ACTIVITY.touch()
    if not fresh_activity:
        os.utime(paths.SESSION_ACTIVITY, (time.time() - 3600, time.time() - 3600))  # last touch an hour ago
    ea = activity.EngineActivity()
    t0 = time.monotonic()
    calls = {"n": 0, "read": 0.0}

    def tick(stage):
        calls["n"] += 1
        if abort_after is not None and time.monotonic() - t0 > abort_after:
            raise RuntimeError("supervisor abort: available RAM 1.5 GiB below 2.0 GiB")
        if busy_from <= time.monotonic() - t0 < busy_until:
            calls["read"] += 0.05  # 0.05 GiB per 0.05 s poll = ~1 GiB/s, like a generating engine
        ea.observe(None if meter_broken else calls["read"], time.time())

    if before:
        before()
    published = []

    def publish(**kw):
        if on_publish:
            on_publish()
        published.append(kw)

    try:
        reason = daemon.serve(FakeEngine(), tick, SESSION_STATE, publish, IDLE, max_lifetime_s,
                              ea, poll_s=0.05, health_every_s=0.5, publish_every_s=0.2, stale_s=stale_s,
                              meter_grace_s=meter_grace_s)
    except RuntimeError as e:
        reason = f"raised: {e}"
    return reason, time.monotonic() - t0, published


r, secs, _ = run_serve()
check("genuinely idle session still unloads by policy", r.startswith("idle for") and secs < IDLE + 1.0, (r, secs))

with patch.object(activity, "live_clients", side_effect=PermissionError(13, "sharing violation")):
    r, _, reports = run_serve(max_lifetime_s=0.4)
    check("unreadable activity registry preserves supervision and maximum lifetime",
          r.startswith("maximum lifetime") and reports[0]["activity"]["reason"] == "activity registry unavailable")
    r, _, _ = run_serve(abort_after=0.25)
    check("supervisor still aborts with an unreadable registry", "supervisor abort" in r, r)

# Re-admission uses the original launch options and the exact admitted target.
launch_state = {**SESSION_STATE, "port": 18081, "idle_timeout_s": 420, "max_lifetime_s": 9000,
                "policy": "stub-policy.json"}
publish_ready(**launch_state)
decision = {"action": "upgrade", "current_gib": 4, "target_gib": 6, "reason": "test"}
with patch.object(session, "readmission", return_value=decision), patch.object(session, "stop") as stop, \
        patch.object(session, "start") as start:
    with activity.Client(launch_state, "interactive"):
        kept = session.ensure("qwen", adapt=True, echo=lambda msg: None)
        check("re-admission leaves an attached interactive session in place",
              kept == launch_state and not stop.called and not start.called)

    with activity.client_gate() as locked:
        code = ("from hermeslab import activity; "
                "gate = activity.client_gate(); print(gate.__enter__()); gate.__exit__(None, None, None)")
        result = subprocess.check_output([sys.executable, "-B", "-c", code], cwd=ROOT, text=True).strip()
        check("registration lock excludes a second Windows process", locked and result == "False", result)

    session.ensure("qwen", adapt=True, ram_budget="auto", echo=lambda msg: None)
    options = start.call_args.kwargs if start.called else {}
    check("re-admission passes the calculated RAM target, context, port and session policy",
          stop.call_count == 1 and {k: v for k, v in options.items() if k != "echo"} == {
              "context": 65536, "port": 18081, "ram_budget": 6, "idle_minutes": 7,
              "max_hours": 2.5, "policy": "stub-policy.json"}, options)

r, secs, pub = run_serve(busy_until=3.0)
check("engine working longer than the idle timeout is not stopped; unloads only after work ends",
      r.startswith("idle for") and secs >= 3.0 + IDLE - 0.2, (r, secs))
check("activity decisions are published for status", any("activity" in p and p["activity"]["source"] == "engine busy"
                                                          for p in pub), pub[:2])


r, secs, _ = run_serve(busy_from=IDLE - 0.05, busy_until=3.0, fresh_activity=True)
check("a request starting just before the idle deadline is not cut off (race between meter samples)",
      r.startswith("idle for") and secs >= 3.0 + IDLE - 0.3, (r, secs))
r, secs, _ = run_serve(meter_broken=True, meter_grace_s=1.0, fresh_activity=True)
check("a meter that never reports cannot hold an idle session past the grace",
      r.startswith("idle for") and IDLE + 0.9 <= secs < IDLE + 2.5, (r, secs))

def stop_soon():
    threading.Timer(1.5, lambda: activity.request_stop(SESSION_STATE)).start()


r, secs, _ = run_serve(busy_until=30.0, before=stop_soon)
check("explicit stop wins during active work", r == "stop requested" and secs < 3.0, (r, secs))
activity.clear_stop(SESSION_STATE)

r, _, _ = run_serve(busy_until=1.0, max_lifetime_s=0.4,
                    before=lambda: activity.request_stop({**SESSION_STATE, "receipt_dir": "previous"}))
check("stop marker for an older session cannot stop its successor", r.startswith("maximum lifetime"), r)

starting = {**SESSION_STATE, "status": "starting"}
stopped = {**SESSION_STATE, "status": "stopped", "reason": "stop requested"}
real_touch = Path.touch
touch_attempts = []


def transient_stop_sharing(path, *args, **kwargs):
    if path == activity.stop_path(starting):
        touch_attempts.append(path)
        if len(touch_attempts) == 1:
            raise PermissionError(13, "sharing violation")
    return real_touch(path, *args, **kwargs)


with patch.object(session, "current", side_effect=[starting, stopped]), patch.object(
    session.time, "sleep"
), patch.object(Path, "touch", transient_stop_sharing):
    result = session.stop(echo=lambda message: None)
check("the stop client targets the starting daemon and retries a sharing violation",
      result == stopped and len(touch_attempts) == 2 and activity.stop_requested(starting), result)
activity.clear_stop(starting)

publication_attempts = []


def share_violation_then_publish():
    publication_attempts.append(time.monotonic())
    if len(publication_attempts) == 1:
        raise PermissionError(13, "sharing violation")
    activity.request_stop(SESSION_STATE)


with activity.Client(SESSION_STATE, "request", in_request=True, deadline_s=10) as request:
    r, _, published = run_serve(busy_until=30.0, on_publish=share_violation_then_publish, max_lifetime_s=2.0)
check("a sharing violation during periodic publication leaves an active request running",
      r == "stop requested" and len(publication_attempts) == 2 and published[0]["activity"]["holds"] == [request.id],
      (r, published))


def fail_publish():
    raise PermissionError(13, "sharing violation")


r, secs, _ = run_serve(busy_until=30.0, abort_after=0.5, on_publish=fail_publish)
check("supervisor abort wins even while periodic activity publication fails",
      r.startswith("raised: supervisor abort") and secs < 3.0, (r, secs))

r, secs, _ = run_serve(busy_until=30.0, max_lifetime_s=1.5)
check("maximum lifetime wins during active work", r.startswith("maximum lifetime") and secs < 3.0, (r, secs))

# stale heartbeat record from a live owner does not hold the session
clear_clients()
activity.CLIENTS.mkdir(parents=True, exist_ok=True)
paths.write_json(activity.CLIENTS / "hung.json", {"id": "hung", "session": key, "owner": ME, "in_request": True,
                                                  "deadline": time.time() + 999, "heartbeat": time.time() - 999})
r, secs, _ = run_serve(stale_s=0.5)
check("a stale heartbeat (hung client) cannot keep the session forever", r.startswith("idle for"), (r, secs))
clear_clients()


# interactive client making progress keeps the session; idle after it detaches
def interactive_for(seconds):
    def go():
        def work():
            c = activity.Client(SESSION_STATE, "interactive", probe=lambda: True).start()
            time.sleep(seconds)
            c.stop()
        threading.Thread(target=work, daemon=True).start()
    return go


r, secs, _ = run_serve(before=interactive_for(3.0))
check("active interactive Hermes beyond the idle timeout is not stopped", r.startswith("idle for")
      and secs >= 3.0 + IDLE - 0.3, (r, secs))
check("its heartbeat record is gone after it exits", not list(activity.CLIENTS.glob("*.json")))

# ------------------------------------------------------------------ long blocking request through session.chat
class Slow(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        time.sleep(3.0)
        body = json.dumps({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                           "usage": {"completion_tokens": 1}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
threading.Thread(target=srv.serve_forever, daemon=True).start()
SESSION_STATE["port"] = srv.server_address[1]
result = {}


def long_request():
    def go():
        def req():
            result["text"] = session.chat([{"role": "user", "content": "hi"}], session=dict(SESSION_STATE))[0]
            os.utime(paths.SESSION_ACTIVITY, (time.time() - 3600, time.time() - 3600))  # ignore chat's final touch
        threading.Thread(target=req, daemon=True).start()
        deadline = time.monotonic() + 2
        while not list(activity.CLIENTS.glob("request-*.json")) and time.monotonic() < deadline:
            time.sleep(0.01)
        os.utime(paths.SESSION_ACTIVITY, (time.time() - 3600, time.time() - 3600))  # only the hold may keep it
    return go


r, secs, _ = run_serve(before=long_request())
check("a blocking request longer than the idle timeout cannot expire its own session",
      result.get("text") == "ok" and r.startswith("idle for") and secs >= 3.0, (r, secs, result))
check("no request record left after the request", not list(activity.CLIENTS.glob("*.json")))

# ------------------------------------------------------------------ unavailable inference: local recovery text
paths.write_json(paths.SESSION, {**SESSION_STATE, "status": "stopped", "reason": "idle for 20.0 min"})
try:
    session.chat([{"role": "user", "content": "hi"}])
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("chat without a session explains local recovery", "hermeslab start --model qwen-flash-next" in msg
      and "--continue" in msg, msg)
check("recovery advice never suggests cloud or another provider",
      all(w not in msg.lower() for w in ("cloud", "openai.com", "api key", "fallback provider")), msg)

# ------------------------------------------------------------------ interactive Hermes wrapper
FAKE_HERMES = """
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

import psutil

profile = Path(sys.argv[1])
ready = Path(sys.argv[2])
time.sleep(float(sys.argv[4]))
with sqlite3.connect(profile / "state.db") as db:
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript('''
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, active INTEGER DEFAULT 1,
            compacted INTEGER DEFAULT 0, _compressed_summary INTEGER DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_messages_session_id ON messages(session_id, id);
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY, parent_session_id TEXT, end_reason TEXT, source TEXT, model_config TEXT
        );
        CREATE TABLE IF NOT EXISTS session_turn_leases (
            conversation_id TEXT PRIMARY KEY, holder TEXT, acquired_at REAL, expires_at REAL
        );
    ''')
    runtime = profile / "runtime"
    runtime.mkdir(exist_ok=True)
    entry = {"pid": os.getpid(), "process_start_time": psutil.Process().create_time(),
             "surface": "cli", "session_id": "stub-conversation"}
    (runtime / "active_sessions.json").write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
    ready.touch()
    for _ in range(int(sys.argv[3])):
        db.execute("INSERT INTO messages(session_id, role) VALUES ('stub-conversation', 'assistant')")
        db.commit()
        time.sleep(0.3)
"""


def run_fake_hermes(profile, echo, *, writes, startup_delay=0, transitions=()):
    real_env = hermes.profile_env
    real_popen = subprocess.Popen
    timers = []
    with tempfile.TemporaryDirectory(dir=TMP) as handoff:
        ready = Path(handoff) / "ready"

        def fake_env(profile, sess, workspace, max_turns, toolsets=("terminal",), interactive=False):
            with patch.object(hermes, "hermes_python", return_value=Path(TMP) / "venv" / "Scripts" / "python.exe"):
                real_env(profile, sess, workspace, max_turns, toolsets, interactive)
            return ([sys.executable, "-c", FAKE_HERMES, str(profile), str(ready), str(writes), str(startup_delay)],
                    dict(os.environ))

        def launch_ready(*args, **kwargs):
            proc = real_popen(*args, **kwargs)
            # Two accelerated heartbeats can elapse before a new Python child
            # initializes its transcript. This fixture starts observation at readiness.
            deadline = time.monotonic() + 10
            while not ready.is_file():
                if proc.poll() is not None:
                    raise AssertionError(f"fake Hermes exited before readiness: {proc.returncode}")
                if time.monotonic() >= deadline:
                    proc.kill()
                    proc.wait(timeout=5)
                    raise AssertionError("fake Hermes startup did not publish readiness")
                time.sleep(0.01)
            for delay, state in transitions:
                timer = threading.Timer(delay, paths.write_json, args=(paths.SESSION, state))
                timer.start()
                timers.append(timer)
            return proc

        with patch.object(hermes, "profile_env", side_effect=fake_env), patch.object(
            hermes.subprocess, "Popen", side_effect=launch_ready
        ):
            try:
                return hermes.interactive(SESSION_STATE, Path(TMP), profile, echo=echo)
            finally:
                for timer in timers:
                    timer.cancel()
                    timer.join()


publish_ready()
out = []
profile = Path(TMP) / "agent-home"
rc = run_fake_hermes(profile, out.append, writes=6, startup_delay=0.6)
cfg = json.loads((profile / "config.yaml").read_text(encoding="utf-8"))
check("interactive Hermes runs to completion with the Hermes-tight retry profile",
      rc == 0 and cfg["agent"]["api_max_retries"] == 1 and cfg["agent"]["auto_recovery_cycles"] == 0, rc)
check("conversation state is kept in the profile", (profile / "state.db").exists())
check("a slow fixture startup leaves no recovery notice or client record on healthy exit",
      not list(activity.CLIENTS.glob("*.json")) and not out, out)

out = []
publish_ready()
aborted = {**SESSION_STATE, "status": "stopped", "reason": "supervisor abort: RAM"}
rc = run_fake_hermes(profile, out.append, writes=8, transitions=[(0.8, aborted)])
check("loss of the session during interactive Hermes prints local recovery at once and after exit",
      len(out) == 2 and "hermeslab start" in out[0] and "supervisor abort" in out[1], out)

# profile config: fast failure only for interactive
cfg_dir = Path(TMP) / "cfg"
try:
    hermes.profile_env(cfg_dir, SESSION_STATE, Path(TMP), 5, interactive=True)
    cfg = json.loads((cfg_dir / "config.yaml").read_text())
    check("interactive profile fails fast on a dead loopback endpoint",
          cfg["agent"]["api_max_retries"] == 1 and cfg["agent"]["auto_recovery_cycles"] == 0, cfg["agent"])
    hermes.profile_env(cfg_dir, SESSION_STATE, Path(TMP), 5)
    cfg = json.loads((cfg_dir / "config.yaml").read_text())
    check("task-step profiles keep Hermes's default retries", "api_max_retries" not in cfg["agent"], cfg["agent"])
except RuntimeError as e:  # managed Hermes Python missing on this machine
    print("SKIP profile config checks:", e)

# ------------------------------------------------------------------ P0-1 follow-ups (2026-12-06)
# Re-attach: a Hermes left open across a session restart registers with the new session, so its long tool runs
# keep that session alive (P0-1: clients 0 after a restart; a 180.6 s tool run left the session idle ~182 s).
clear_clients()
publish_ready()
events = []
lease.acquire("session:qwen-flash-next", port=SESSION_STATE["port"])
c = activity.Client(SESSION_STATE, "interactive", child=ME, probe=lambda: True,
                    reattach=lambda s: s.get("model_id") == "stub-model",
                    on_lost=lambda s: events.append(("lost", s.get("reason"))),
                    on_attach=lambda s: events.append(("attach", s.get("receipt_dir")))).start()
paths.write_json(paths.SESSION, {**SESSION_STATE, "status": "stopped", "reason": "idle for 3.0 min"})
time.sleep(0.4)
check("a re-attaching client is removed from the stopped session",
      not c.path.exists() and events == [("lost", "idle for 3.0 min")], events)
S2 = {**SESSION_STATE, "receipt_dir": str(Path(TMP) / "sessions" / "s2")}
paths.write_json(paths.SESSION, {**S2, "status": "starting"})
time.sleep(0.4)
check("a client does not attach to a session that is not ready", not c.path.exists() and len(events) == 1, events)
paths.write_json(paths.SESSION, S2)
time.sleep(0.6)
check("a client re-attaches to a compatible new ready session and reports it",
      events[-1:] == [("attach", S2["receipt_dir"])] and c.lost is None
      and [r["id"] for r in activity.live_clients(S2)] == [c.id], events)
before = c.rec["last_activity"]
time.sleep(0.5)
check("a re-attached client's progress feeds the new session's idle timer",
      c.rec["last_activity"] > before and json.loads(c.path.read_text())["session"] == activity.session_key(S2))
paths.write_json(paths.SESSION, {**S2, "status": "stopped", "reason": "stop requested"})
time.sleep(0.4)
check("a second loss after re-attaching is reported with its own reason",
      events[-1] == ("lost", "stop requested") and not c.path.exists(), events)
c.stop()
check("a stopped client no longer watches for sessions", not c._thread.is_alive())

events = []
publish_ready()
c = activity.Client(SESSION_STATE, "interactive", child=ME, reattach=lambda s: False,
                    on_attach=lambda s: events.append("attach")).start()
paths.write_json(paths.SESSION, {**SESSION_STATE, "status": "stopped", "reason": "idle"})
time.sleep(0.3)
paths.write_json(paths.SESSION, {**S2, "model_id": "another-model"})
time.sleep(0.4)
check("a client does not attach to an incompatible session", not events and not activity.live_clients(S2), events)
c.stop()


def failing_check(s):
    raise RuntimeError("invalid port")


publish_ready()
c = activity.Client(SESSION_STATE, "interactive", child=ME, reattach=failing_check).start()
paths.write_json(paths.SESSION, {**SESSION_STATE, "status": "stopped", "reason": "idle"})
time.sleep(0.3)
paths.write_json(paths.SESSION, S2)
time.sleep(0.4)
check("a failing compatibility check means: do not attach", not activity.live_clients(S2) and c._thread.is_alive())
c.stop()
clear_clients()

# Interactive wrapper: lost, then ready again on the same endpoint/model/context -> attached; nothing after exit.
out = []
publish_ready()
S3 = {**SESSION_STATE, "receipt_dir": str(Path(TMP) / "sessions" / "s3")}
idle = {**SESSION_STATE, "status": "stopped", "reason": "idle for 3.0 min"}
rc = run_fake_hermes(profile, out.append, writes=10, transitions=[(0.6, idle), (1.4, S3)])
check("an open Hermes re-attaches after a restart and prints no stale recovery on exit",
      rc == 0 and len(out) == 2 and "idle for 3.0 min" in out[0] and "ready again" in out[1], out)

# Two losses without a compatible restart: the exit notice carries the latest reason (P0-1 finding 7).
out = []
publish_ready()
stopped = {**S3, "status": "stopped", "reason": "stop requested"}
rc = run_fake_hermes(profile, out.append, writes=10, transitions=[(0.5, idle), (1.0, S3), (1.8, stopped)])
check("the exit notice reports the latest stop, not the first",
      len(out) == 4 and "stop requested" in out[-1] and "idle for" not in out[-1], out)

# Change the profile while detached, then publish a compatible replacement from the loss hook.
out = []
publish_ready()


def drift_on_loss(message):
    out.append(message)
    if message.startswith("\n[hermeslab] Local inference") and "idle for" in message:
        config = profile / "config.yaml"
        cfg = json.loads(config.read_text(encoding="utf-8"))
        cfg["providers"]["athena-local"]["base_url"] = "http://127.0.0.1:1/v1"
        config.write_text(json.dumps(cfg), encoding="utf-8")
        paths.write_json(paths.SESSION, S3)


rc = run_fake_hermes(profile, drift_on_loss, writes=10, transitions=[(0.6, idle)])
check("drift during loss blocks registration and gives managed relaunch guidance",
      rc == 0 and not any("ready again" in message for message in out)
      and any("WARNING" in message and "hermeslab agent --continue" in message for message in out), out)
lease.release(ME)
clear_clients()

# Telemetry consent is pre-seeded as off with the installed offer version (P0-1 finding 1).
fake_install = Path(TMP) / "install"
fake_python = fake_install / "venv" / "Scripts" / "python.exe"
fake_python.parent.mkdir(parents=True, exist_ok=True)
consent = fake_install / "workspace" / hermes.CONSENT_SOURCE
real_python = hermes.hermes_python
hermes.hermes_python = lambda: fake_python
try:
    hermes.profile_env(cfg_dir, SESSION_STATE, Path(TMP), 5, interactive=True)
    metrics = json.loads((cfg_dir / "config.yaml").read_text())["telemetry"]["shared_metrics"]
    check("telemetry is pre-seeded off with the fallback offer version when the source is absent",
          metrics == {"enabled": False, "send": False, "offer_version": hermes.METRICS_OFFER_VERSION}, metrics)
    consent.parent.mkdir(parents=True, exist_ok=True)
    consent.write_text("OFFER_VERSION = 7\n", encoding="utf-8")
    hermes.profile_env(cfg_dir, SESSION_STATE, Path(TMP), 5)
    metrics = json.loads((cfg_dir / "config.yaml").read_text())["telemetry"]["shared_metrics"]
    check("the installed Hermes's offer version settles the consent for task steps too",
          metrics["offer_version"] == 7 and metrics["enabled"] is False and metrics["send"] is False, metrics)
    consent.write_text("OFFER_VERSION = compute()\n", encoding="utf-8")
    check("a non-literal offer version falls back to the constant",
          hermes.metrics_offer_version(fake_install / "workspace") == hermes.METRICS_OFFER_VERSION)

    # Config drift: the written profile is clean; provider or fallback changes are reported (finding 6).
    hermes.profile_env(cfg_dir, SESSION_STATE, Path(TMP), 5, interactive=True)
    clean = json.loads((cfg_dir / "config.yaml").read_text())
    check("the profile hermeslab writes has no drift", hermes.config_drift(cfg_dir) == [],
          hermes.config_drift(cfg_dir))

    def drift_with(change):
        cfg = json.loads(json.dumps(clean))
        change(cfg)
        (cfg_dir / "config.yaml").write_text(json.dumps(cfg), encoding="utf-8")
        return hermes.config_drift(cfg_dir)

    check("an added fallback provider is reported",
          any("fallback" in p for p in drift_with(lambda c: c.update(fallback_providers=[{"provider": "openrouter"}]))))
    check("a switched model provider is reported",
          any("model provider" in p for p in drift_with(lambda c: c["model"].update(provider="openrouter"))))
    check("an added provider is reported",
          any("providers added" in p for p in drift_with(lambda c: c["providers"].update(nous={"base_url": "x"}))))
    check("an auxiliary route left on auto is reported",
          any("vision" in p for p in drift_with(lambda c: c["auxiliary"]["vision"].update(provider="auto"))))
    check("a delegation fallback is reported",
          any("delegation" in p for p in drift_with(lambda c: c["delegation"].update(fallback_providers=["x"]))))
    (cfg_dir / "config.yaml").write_text("model:\n  provider: [unclosed\n", encoding="utf-8")
    check("an unparseable change is reported, never assumed safe", hermes.config_drift(cfg_dir) != [],
          hermes.config_drift(cfg_dir))
    (cfg_dir / "config.yaml").unlink()
    check("a missing config is reported", hermes.config_drift(cfg_dir) == ["config.yaml is missing"])

    hermes.profile_env(cfg_dir, SESSION_STATE, Path(TMP), 5, interactive=True)
    import psutil
    reports = []
    probe = hermes.HermesProgress(cfg_dir, psutil.Process(), {}, on_drift=reports.append)
    probe()
    check("an unchanged profile raises no drift report", reports == [], reports)
    time.sleep(0.05)
    drift_with(lambda c: c.update(fallback_providers=[{"provider": "openrouter"}]))
    probe()
    probe()
    check("a drift made during the session is reported once by the activity probe",
          len(reports) == 1 and any("fallback" in p for p in reports[0]), reports)
finally:
    hermes.hermes_python = real_python

text = session.recovery_text({**SESSION_STATE, "port": 18080},
                             observed={"status": "ready", "model": "another-model", "port": 18081},
                             workspace=Path(TMP) / "original work")
check("managed recovery preserves the original model, context, endpoint and workspace",
      "hermeslab start --model qwen-flash-next --context 65536 --port 18080" in text
      and "http://127.0.0.1:18080/v1" in text and "another-model" not in text and "18081" not in text
      and f'hermeslab agent --continue --workspace "{Path(TMP) / "original work"}"' in text
      and "egress is outside" in text and "nothing was sent" not in text, text)

srv.shutdown()
print("\nALL PASSED" if not failures else f"\n{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
