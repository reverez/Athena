"""Client side of the session lifecycle: start, reuse, switch and stop the daemon-owned engine."""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

from . import activity, lease, ownership, recovery, registry
from .broker import client_base_url
from .engine import engines_running, loopback_opener, port_free
from .paths import (DEFAULT_PORT, ROOT, SESSION, SESSION_ACTIVITY, STATE, ensure_state, read_json,
                    write_json, utc)


class RecoveryBlocked(lease.RecoveryRequired):
    """start() refusal while the recovery barrier exists; the message carries the explicit recovery steps."""

    def __init__(self, info):
        RuntimeError.__init__(self, recovery.instructions(info))
        self.holder = self.marker = info
        self.info = info


def current(strict=False):
    """Session state, corrected if its daemon died without cleaning up."""
    if strict:
        try:
            s = json.loads(SESSION.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            s = None
        if s is not None and not isinstance(s, dict):
            raise ValueError("invalid session record")
    else:
        s = read_json(SESSION)
    if not s:
        return None
    if s.get("status") in ("starting", "ready", "stopping") and not ownership.alive(s.get("daemon")):
        s["status"] = "lost"
    return s


def ready():
    s = current()
    return s if s and s.get("status") == "ready" else None


def touch():
    SESSION_ACTIVITY.touch()


def start(model, context=None, port=DEFAULT_PORT, ram_budget="auto", idle_minutes=20, max_hours=4,
          wait=True, timeout=540, echo=print, policy=None, on_spawn=None):
    ensure_state()
    info = recovery.inspect(port=port)
    if info["present"]:  # checked before anything else; never cleared or worked around here
        raise RecoveryBlocked(info)
    model = registry.resolve(model)
    registry.launchable(model)
    s = current()
    if s and s["status"] == "ready" and s["model"] == model and (context is None or s["context"] == context):
        touch()
        return s
    if s and s["status"] in ("starting", "ready", "stopping"):
        raise RuntimeError(f"a {s['model']} session is {s['status']}; stop it first (hermeslab stop)")
    if s and s["status"] == "lost":
        recover(echo=echo)
    holder = lease.holder()
    if holder:
        raise RuntimeError(f"inference lease is held by {holder['purpose']} (pid {holder['owner']['pid']}); "
                           "not overlapping inference")
    if engines_running():
        raise RuntimeError(f"an engine not owned by a Hermes-Lab session is running: {engines_running()}")
    if not port_free(port):
        raise RuntimeError(f"port {port} is busy")
    cmd = [sys.executable, "-B", "-m", "hermeslab.daemon", "--model", model, "--port", str(port),
           "--ram-budget-gib", str(ram_budget), "--idle-minutes", str(idle_minutes), "--max-hours", str(max_hours)]
    if context:
        cmd += ["--context", str(context)]
    if policy is not None:
        cmd += ["--policy", str(policy)]
    log = (STATE / "daemon.log").open("a", encoding="utf-8")
    log.write(f"\n=== {utc()} {' '.join(cmd)}\n")
    log.flush()
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    old = read_json(SESSION) or {}
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=flags, close_fds=True)
    if on_spawn is not None:
        on_spawn(proc.pid)
    if not wait:
        return {"status": "starting", "daemon_pid": proc.pid}
    deadline = time.monotonic() + timeout
    shown = None
    while time.monotonic() < deadline:
        time.sleep(1)
        s = read_json(SESSION) or {}
        if s.get("daemon", {}).get("pid") != proc.pid:
            if proc.poll() is not None:
                raise RuntimeError(f"session daemon exited {proc.returncode}; see state/daemon.log")
            continue
        if s.get("status") != shown:
            shown = s.get("status")
            extra = f" (RAM budget {s['ram_budget_gib']} GiB)" if s.get("ram_budget_gib") else ""
            echo(f"session {model}: {shown}{extra}")
        if s.get("status") == "ready":
            return s
        if s.get("status") in ("failed", "stopped"):
            raise RuntimeError(f"session failed: {s.get('reason')}")
    raise TimeoutError("session did not become ready in time; it will stop itself, see state/daemon.log")


def stop(timeout=90, echo=print, expected=None):
    s = current()
    if not s:
        return s
    if expected is not None and not activity.same_session(expected, s):
        return None
    final = ("stopped", "failed")
    if s["status"] == "lost":
        return recover(echo=echo)
    if s["status"] not in final:
        activity.request_stop(s)
    original = s
    deadline = time.monotonic() + timeout
    while True:
        if s:
            if not activity.same_session(original, s):
                return original
            if s["status"] == "lost":
                return recover(echo=echo)
            if s["status"] in final:
                pending = "lease_released" in s and s["lease_released"] is None
                if not pending or not ownership.alive(s.get("daemon")):
                    echo(f"session stopped ({s.get('reason')})")
                    return s
        if time.monotonic() >= deadline:
            raise TimeoutError("session daemon is still finishing shutdown; inspect hermeslab status")
        time.sleep(1)
        s = current()


def recover(echo=print):
    """Clean up after a daemon that died: terminate only its recorded, still-matching processes."""
    s = read_json(SESSION) or {}
    report = {"recovered": utc()}
    if ownership.live_or_unknown(s.get("daemon")):
        raise RuntimeError("cannot verify that the session daemon has exited; inspect status")
    records = s.get("engine_processes") or []
    report["cleanup"] = ownership.terminate_owned(records) if records else None
    if (report["cleanup"] or {}).get("refused") or any(ownership.live_or_unknown(owner) for owner in records):
        lease.require_recovery("session recovery found surviving owned processes",
                               run=s.get("receipt_dir"), processes=records)
        raise RecoveryBlocked(recovery.inspect())
    # Preserve the originating daemon's evidence for stale clearance. A new owner may
    # claim the authority after the old descendants exit, so recovery never publishes SESSION.
    recovered = {**s, "status": "stopped", "reason": "recovered after daemon loss", "recovery": report}
    echo(f"recovered lost session: {json.dumps(report)}")
    info = recovery.inspect()
    if info["present"]:
        echo(recovery.instructions(info))
    return recovered


def readmission(s):
    """Measure and decide (no action) whether the ready Strata session should be relaunched with another
    RAM budget. See resource_supervisor.readmit."""
    import psutil
    import resource_supervisor as rs  # scripts/ is on sys.path via paths
    if not s or s.get("engine") != "strata" or not s.get("ram_budget_gib"):
        return None
    pids = [r["pid"] for r in s.get("engine_processes", [])
            if r["name"].lower() in rs.EngineMeter.ENGINE_NAMES and ownership.still_ours(r) is not None]
    m = rs.EngineMeter(gpu_every_s=1e9).read(pids)
    import datetime
    started = s.get("ready_at") or s.get("started")
    age = (datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(started)).total_seconds() \
        if started else 0
    return rs.readmit(s["ram_budget_gib"], psutil.virtual_memory().available / 2**30, m.get("engine_wset_gib"),
                      s["context"], age)


def stop_if_unattached(s, echo=print):
    with activity.client_gate() as acquired:
        if not acquired:
            return False
        try:
            latest = current(strict=True)
            if not activity.same_session(latest, s) or latest["status"] != "ready":
                return False
            # A client with a delayed heartbeat can still be attached.
            if activity.live_clients(s, stale_s=float("inf"), clean=False):
                return False
        except (OSError, AttributeError, TypeError, ValueError):
            return False
        return stop(echo=echo, expected=s)


def ensure(model, context=None, echo=print, adapt=False, can_replace=None, **kw):
    """Make sure `model` is the ready session, switching (stop then start) if another model is loaded.
    adapt=True (only at a boundary where no request is in flight, e.g. between task steps): relaunch the
    engine with a re-admitted RAM budget when resource_supervisor.readmit says so. Decisions are logged
    to state/readmission.jsonl."""
    model = registry.resolve(model)
    s = ready()
    if s and s["model"] == model and (context is None or s["context"] == context):
        if adapt and (can_replace is None or can_replace(s)):
            d = readmission(s)
            if d:
                with (STATE / "readmission.jsonl").open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"utc": utc(), "session": s.get("receipt_dir"), **d}) + "\n")
                if d["action"] in ("upgrade", "downgrade"):
                    if stop_if_unattached(s, echo):
                        echo(f"re-admission: {d['action']} RAM budget {d['current_gib']} -> {d['target_gib']} GiB "
                             f"({d['reason']}); relaunching at this step boundary")
                        options = {**kw, "ram_budget": d["target_gib"]}
                        if "port" in s:
                            options["port"] = s["port"]
                        if "idle_timeout_s" in s:
                            options["idle_minutes"] = s["idle_timeout_s"] / 60
                        if "max_lifetime_s" in s:
                            options["max_hours"] = s["max_lifetime_s"] / 3600
                        if "policy" in s:
                            options["policy"] = s["policy"]
                        return start(model, context=s["context"], echo=echo, **options)
                    echo("Re-admission deferred because the session is attached, changed, or its state is unavailable.")
        touch()
        return s
    if s:
        echo(f"switching session {s['model']} -> {model}")
        if (can_replace is not None and not can_replace(s)) or not stop_if_unattached(s, echo):
            raise RuntimeError("Cannot switch while the session is attached, changing, or its state is unavailable.")
    return start(model, context=context, echo=echo, **kw)


def recovery_text(s=None, model=None, *, observed=None, workspace=None):
    """Use the original managed settings and the latest observation about session loss."""
    s = s if s is not None else current()
    target = s or {}
    state = observed if observed is not None else target
    model = model or target.get("model") or "qwen"
    why = state.get("status") or "no session"
    if state.get("reason"):
        why += f": {state['reason']}"
    ctx = f" --context {target['context']}" if target.get("context") else ""
    port = target.get("port")
    port_arg = f" --port {port}" if type(port) is int and 0 < port <= 65535 else ""
    try:
        endpoint = f" ({client_base_url(target)})" if port_arg else ""
    except RuntimeError:
        endpoint = ""
    resume = "hermeslab agent --continue"
    if workspace is not None:
        resume += f' --workspace "{workspace}"'
    lines = [f"Local inference for {model} is not available ({why}).",
             "Check memory and engine state first with:  hermeslab status",
             f"Restore the original managed session{endpoint}:  hermeslab start --model {model}{ctx}{port_arg}",
             f"If activity registration does not resume or a configuration warning appears, exit Hermes "
             f"and relaunch from the same workspace with:  {resume}",
             "Release A profile checks are advisory. Network egress is outside the execution boundary."]
    if state.get("status") == "lost":
        lines.insert(2, "The session daemon died: run  hermeslab stop  (recovers its recorded engine processes) "
                        "before starting again.")
    return "\n".join(lines)


def chat(messages, max_tokens=1024, temperature=0.2, timeout=900, session=None):
    """One chat completion against the ready session. Returns (text, usage, seconds).
    The request is registered as an in-flight client (activity.Client), so a request longer than the idle
    timeout cannot let the daemon stop its own session; the hold ends with the request (or its deadline)."""
    s = session or ready()
    if not s:
        raise RuntimeError("no ready session\n" + recovery_text())
    endpoint = client_base_url(s)
    touch()
    body = json.dumps({"model": s["model_id"], "messages": messages, "max_tokens": max_tokens,
                       "temperature": temperature, "stream": False}).encode()
    req = urllib.request.Request(f"{endpoint}/chat/completions", data=body,
                                 headers={"Content-Type": "application/json"})
    opener = loopback_opener()
    t = time.monotonic()
    try:
        with activity.Client(s, "request", in_request=True, deadline_s=timeout + 60):
            with opener.open(req, timeout=timeout) as r:
                data = json.load(r)
    except (urllib.error.URLError, ConnectionError) as e:
        latest = current()
        if not latest or latest.get("status") != "ready" or not activity.same_session(latest, s):
            raise RuntimeError(f"local inference became unavailable during the request ({e})\n"
                               + recovery_text(s, observed=latest or {"status": "missing"})) from e
        raise
    touch()
    choice = data["choices"][0]
    text = choice["message"].get("content") or ""
    usage = dict(data.get("usage", {}), finish_reason=choice.get("finish_reason"))
    return text, usage, time.monotonic() - t
