"""Recovery barrier visibility and guarded clearing (issue #7, Phase 0 P0-4).

The barrier (state/recovery-required.json, see lease.py) is written when a run could not prove its cleanup. This
module only reads and explains it; `status` and `start` use inspect() and instructions(). clear() removes it only
after an operator has inspected it (they must quote its token) and only with proof that nothing it could protect is
still running: no recorded owner alive, no inference engine running, no live lease holder, no live session daemon
or recorded session engine process, and the session port free. Nothing here terminates a process.
"""
import json
import shutil

from . import lease, ownership
from .paths import DEFAULT_PORT, LEASE, SESSION, read_json, utc

CLEAR_COMMAND = "python -B scripts/Clear-InferenceRecovery.py"
CORRUPT_TOKEN = "unreadable"


def _defaults(alive_fn, engines_fn, port_free_fn):
    if engines_fn is None or port_free_fn is None:
        from .engine import engines_running, port_free
        engines_fn = engines_fn or engines_running
        port_free_fn = port_free_fn or port_free
    return alive_fn or ownership.alive, engines_fn, port_free_fn


def token(marker):
    """What the operator quotes to confirm they inspected this barrier: its creation time, or 'unreadable'."""
    return (marker or {}).get("created") or CORRUPT_TOKEN


def inspect(path=LEASE, session_path=SESSION, port=DEFAULT_PORT, alive_fn=None, engines_fn=None, port_free_fn=None):
    """Read-only description of the barrier and of everything clear() would need to prove. Never raises for a
    missing or corrupt barrier."""
    alive_fn, engines_fn, port_free_fn = _defaults(alive_fn, engines_fn, port_free_fn)
    p = lease.recovery_path(path)
    info = {"present": p.exists(), "path": str(p)}
    if not info["present"]:
        return info
    raw = None
    try:
        raw = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        pass
    corrupt = not isinstance(raw, dict)
    marker = raw if not corrupt else {}
    procs = []
    for r in marker.get("processes") or []:
        procs.append({"pid": r.get("pid") if isinstance(r, dict) else None,
                      "name": r.get("name") if isinstance(r, dict) else None,
                      "alive": bool(isinstance(r, dict) and alive_fn(r))})
    writers = []
    for ev in marker.get("events") or []:
        w = ev.get("writer") if isinstance(ev, dict) else None
        if isinstance(w, dict):
            writers.append({"pid": w.get("pid"), "name": w.get("name"), "at": ev.get("created")})
    session = read_json(session_path) or {}
    session_procs = [r for r in ([session.get("daemon")] + list(session.get("engine_processes") or [])) if r]
    try:
        engines = engines_fn()
    except Exception as e:  # noqa: BLE001 - unknown counts as a blocker
        engines = [{"error": repr(e)[:200]}]
    holder = read_json(path)
    holder_alive = bool(holder and alive_fn(holder.get("owner")))
    info.update(corrupt=corrupt, created=marker.get("created"), reason=marker.get("reason") if not corrupt else
                "unreadable recovery marker", run=marker.get("run"), token=token(marker if not corrupt else None),
                recorded_processes=procs, writers=writers, events=len(marker.get("events") or []),
                engines=engines, lease_holder=holder if holder_alive else None,
                session_processes_alive=[{"pid": r.get("pid"), "name": r.get("name")} for r in session_procs
                                         if alive_fn(r)],
                port=port, port_free=bool(port_free_fn(port)))
    blockers = []
    if corrupt:
        blockers.append("barrier unreadable: recorded owners unknown; check Task Manager for strata.exe, "
                        "inferssd*.exe and python.exe processes of this lab before clearing")
    blockers += [f"recorded owner alive: pid {r['pid']} {r['name']}" for r in procs if r["alive"]]
    blockers += [f"inference engine running: {e}" for e in engines]
    if holder_alive:
        blockers.append(f"inference lease held by live {holder.get('purpose')} (pid {holder['owner'].get('pid')})")
    blockers += [f"session process alive: pid {r['pid']} {r['name']}" for r in info["session_processes_alive"]]
    if not info["port_free"]:
        blockers.append(f"port {port} busy")
    # an unreadable barrier is a reason to inspect carefully, not a permanent block: clearing it needs the token
    info["clear_blockers"] = [b for b in blockers if not b.startswith("barrier unreadable")]
    info["warnings"] = [b for b in blockers if b.startswith("barrier unreadable")]
    return info


def summary(info):
    """One line for `hermeslab status`."""
    if not info["present"]:
        return "none"
    who = ", ".join(f"{r['pid']} {r['name']} ({'ALIVE' if r['alive'] else 'gone'})"
                    for r in info["recorded_processes"]) or "none recorded"
    return (f"REQUIRED since {info['created'] or '?'}: {info['reason']} (run {info['run']}); recorded owners: {who}; "
            f"see: {CLEAR_COMMAND}")


def instructions(info):
    """Explicit, local-only steps. Never suggests deleting the file by hand or a cloud fallback."""
    lines = [f"inference recovery required: {summary(info)}",
             "No session, benchmark or experiment can start until the barrier is cleared. Steps:",
             f"  1. Inspect: {CLEAR_COMMAND}   (shows the record, the recorded owners and what blocks clearing)",
             "  2. If a recorded process or engine is still running, end it yourself after checking it is the lab's",
             "     (Task Manager; hermeslab status). Nothing is terminated automatically.",
             f"  3. Clear: {CLEAR_COMMAND} --clear --inspected {info.get('token') or CORRUPT_TOKEN}"]
    for b in info.get("clear_blockers") or []:
        lines.append(f"  blocking clear now: {b}")
    for w in info.get("warnings") or []:
        lines.append(f"  warning: {w}")
    return "\n".join(lines)


class ClearRefused(RuntimeError):
    pass


def clear(inspected, path=LEASE, session_path=SESSION, port=DEFAULT_PORT, alive_fn=None, engines_fn=None,
          port_free_fn=None):
    """Clear after inspection and proof. Raises ClearRefused; returns the cleared record (None if absent)."""
    info = inspect(path, session_path, port, alive_fn, engines_fn, port_free_fn)
    if not info["present"]:
        return None
    if inspected != info["token"]:
        raise ClearRefused(f"inspection token does not match: run `{CLEAR_COMMAND}` and pass "
                           f"--inspected {info['token']}")
    if info["clear_blockers"]:
        raise ClearRefused("recovery barrier kept: " + "; ".join(info["clear_blockers"]))
    p = lease.recovery_path(path)
    if info["corrupt"]:  # keep the raw bytes as evidence before lease.clear_recovery replaces them
        shutil.copyfile(p, p.with_name("recovery-cleared-" + "".join(c for c in utc() if c.isalnum())[:15]
                                       + "-raw.json"))
    alive_fn, engines_fn, _ = _defaults(alive_fn, engines_fn, port_free_fn)
    try:  # lease.clear_recovery re-checks recorded owners and engines itself
        return lease.clear_recovery(path, alive_fn=alive_fn, engines_fn=engines_fn)
    except RuntimeError as e:
        raise ClearRefused(str(e)) from e
