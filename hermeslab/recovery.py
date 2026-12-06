"""Describe recovery for the operator and delegate all guarded changes to the lease authority."""
from . import lease, ownership
from .paths import DEFAULT_PORT, SESSION, read_json

CLEAR_COMMAND = "python -B scripts/Clear-InferenceRecovery.py"


def _defaults(alive_fn, engines_fn, port_free_fn):
    from .engine import engines_running, port_free
    return alive_fn or ownership.alive, engines_fn or engines_running, port_free_fn or port_free


def inspect(path=None, session_path=SESSION, port=DEFAULT_PORT, alive_fn=None, engines_fn=None, port_free_fn=None):
    """Read-only description of the recovery state and known blockers."""
    authority = lease.inspect(path)
    barriers = authority["barriers"]
    info = {"present": bool(barriers or authority["stale"]), "path": str(lease.recovery_path(path))}
    if not info["present"]:
        return info

    alive_fn, engines_fn, port_free_fn = _defaults(alive_fn, engines_fn, port_free_fn)
    marker = authority["barrier"] or {}
    corrupt = authority["barrier_corrupt"] or authority["owner_unknown"]
    if barriers:
        info["path"] = str(barriers[0][0])
    records = [record for _, record, unreadable in barriers if not unreadable]
    processes = [{"pid": owner["pid"], "name": owner["name"], "alive": alive_fn(owner)}
                 for record in records for owner in record.get("processes", [])]
    writers = []
    for record in records:
        for event in record.get("events", []):
            writer = event.get("writer") if isinstance(event, dict) else None
            if isinstance(writer, dict):
                writers.append({"pid": writer.get("pid"), "name": writer.get("name"), "at": event.get("created")})

    session = read_json(session_path) or {}
    session_ports = []
    session_processes = []
    if isinstance(session, dict):
        session_ports = [session["port"]] if session.get("port") else []
        session_owners = [session.get("daemon"), *(session.get("engine_processes") or [])]
        if session.get("status") in ("stopped", "failed") and session.get("cleanup_ok") is True:
            session_owners = []
        session_processes = [{"pid": owner.get("pid"), "name": owner.get("name")}
                             for owner in session_owners if isinstance(owner, dict) and alive_fn(owner)]

    blockers = []
    warnings = []
    if corrupt:
        warnings.append("Unreadable inference authority. Inspect the records and verify the lab processes manually.")
        blockers.append("unreadable inference authority")
    blockers += [f"recorded owner alive: pid {r['pid']} {r['name']}" for r in processes if r["alive"]]
    blockers += [f"session process alive: pid {r['pid']} {r['name']}" for r in session_processes]
    holder = authority["holder"]
    if holder:
        blockers.append(f"inference lease held by live {holder['purpose']} (pid {holder['owner']['pid']})")
    try:
        engines = engines_fn()
    except Exception as e:  # failed probe must block clearing
        engines = [{"error": repr(e)[:200]}]
    blockers += [f"inference engine running or unverified: {engine}" for engine in engines]
    try:
        ports = sorted({DEFAULT_PORT, port, *session_ports,
                        *(p for record in [*records, *authority["stale_records"]] for p in record.get("ports", []))})
        checked_ports = {str(p): port_free_fn(p) for p in ports}
    except (OSError, TypeError, ValueError):
        checked_ports = {str(port): False}
    blockers += [f"port {p} busy or unverified" for p, free in checked_ports.items() if not free]
    info.update(corrupt=corrupt, created=marker.get("created"), run=marker.get("run"),
                reason=marker.get("reason", "stale or unverified inference owner"),
                token=authority["recovery_token"], recorded_processes=processes, writers=writers,
                engines=engines, lease_holder=holder, session_processes_alive=session_processes,
                port=port, port_free=checked_ports.get(str(port), False), ports=checked_ports,
                locations=[str(p) for p in authority["locations"]],
                clear_blockers=blockers, warnings=warnings)
    return info


def summary(info):
    if not info["present"]:
        return "none"
    owners = ", ".join(f"{r['pid']} {r['name']} ({'ALIVE' if r['alive'] else 'gone'})"
                       for r in info["recorded_processes"]) or "none recorded"
    return (f"REQUIRED: {info['reason']} (run {info['run']}); recorded owners: {owners}; "
            f"see {CLEAR_COMMAND}")


def instructions(info):
    lines = [f"inference recovery required: {summary(info)}",
             f"  1. Inspect: {CLEAR_COMMAND}",
             "  2. Verify process ownership in Task Manager and resolve the listed blockers.",
             f"  3. After inspection, clear: {CLEAR_COMMAND} --clear --inspected {info.get('token')}"]
    if info["corrupt"]:
        lines[3] = "  3. Inspect the unreadable record with the operator before clearing."
    return "\n".join([*lines, *(f"  blocking clear now: {b}" for b in info["clear_blockers"])])


class ClearRefused(RuntimeError):
    pass


def clear(inspected, path=None, session_path=SESSION, port=DEFAULT_PORT, alive_fn=None, engines_fn=None,
          port_free_fn=None):
    """Clear the inspected record only if the authority and its safety checks still agree."""
    info = inspect(path, session_path, port, alive_fn, engines_fn, port_free_fn)
    if not info["present"]:
        return None
    if not inspected or inspected != info["token"]:
        raise ClearRefused(f"inspection token does not match; run {CLEAR_COMMAND} again")
    if info["clear_blockers"]:
        raise ClearRefused("recovery kept: " + "; ".join(info["clear_blockers"]))
    _, engines_fn, port_free_fn = _defaults(alive_fn, engines_fn, port_free_fn)
    options = dict(inspected=inspected, session_path=session_path, port=port, alive_fn=alive_fn,
                   engines_fn=engines_fn, port_free_fn=port_free_fn)
    try:
        if lease.recovery_required(path) is not None:
            return lease.clear_recovery(path, **options)
        return lease.clear_stale(path, **options)
    except (OSError, RuntimeError, TypeError, ValueError) as e:
        raise ClearRefused(str(e)) from e
