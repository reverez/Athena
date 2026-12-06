"""Exclusive inference lease so sessions and benchmarks never overlap on this machine.

Recovery barrier: a run that cannot prove its cleanup (an owned process, engine or port survived) writes
state/recovery-required.json. Unlike the lease, the barrier does not go stale when its writer exits: acquire()
refuses while it exists, so no new inference starts until an operator has inspected the machine and cleared it
with clear_recovery() (scripts/Clear-InferenceRecovery.py), which itself refuses while a recorded process or any
engine is still running.
"""
import json
import os

from . import ownership
from .paths import LEASE, ensure_state, read_json, utc


class LeaseBusy(RuntimeError):
    def __init__(self, holder):
        super().__init__(f"inference lease held by {holder.get('purpose')} (pid {holder.get('owner', {}).get('pid')}, "
                         f"since {holder.get('acquired')})")
        self.holder = holder


class RecoveryRequired(LeaseBusy):
    """A previous run could not prove its cleanup. A LeaseBusy, so every existing caller already refuses."""

    def __init__(self, marker):
        RuntimeError.__init__(self, f"inference recovery required since {marker.get('created')}: "
                                    f"{marker.get('reason')} (run {marker.get('run')}); inspect, then clear with "
                                    f"scripts/Clear-InferenceRecovery.py")
        self.holder = marker
        self.marker = marker


def recovery_path(path=LEASE):
    return path.with_name("recovery-required.json")


def recovery_required(path=LEASE):
    """The barrier record, or None. An unreadable barrier still blocks (fail closed)."""
    p = recovery_path(path)
    if not p.exists():
        return None
    return read_json(p) or {"reason": "unreadable recovery marker", "created": None, "run": None}


def require_recovery(reason, run=None, processes=(), details=None, path=LEASE):
    """Write or extend the barrier. processes: ownership records that may still be alive."""
    ensure_state()
    p = recovery_path(path)
    event = {"created": utc(), "reason": reason, "run": str(run) if run else None, "details": details,
             "writer": ownership.me()}
    marker = recovery_required(path) or {"created": event["created"], "reason": reason, "run": event["run"]}
    marker = dict(marker)
    marker["processes"] = list(marker.get("processes") or []) + list(processes)
    marker["events"] = list(marker.get("events") or []) + [event]
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(marker, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, p)
    return marker


def clear_recovery(path=LEASE, alive_fn=ownership.alive, engines_fn=None):
    """Clear the barrier after inspection. Refuses while a recorded process or any engine is running.
    The cleared record is kept as recovery-cleared-<time>.json for evidence. Returns it, or None if absent."""
    marker = recovery_required(path)
    if marker is None:
        return None
    if engines_fn is None:
        from .engine import engines_running as engines_fn
    still = [r for r in marker.get("processes") or [] if alive_fn(r)]
    engines = engines_fn()
    if still or engines:
        raise RuntimeError(f"recovery barrier kept: recorded processes alive {[r.get('pid') for r in still]}, "
                           f"engines running {engines}")
    p = recovery_path(path)
    marker = dict(marker, cleared=utc())
    keep = p.with_name("recovery-cleared-" + "".join(c for c in marker["cleared"] if c.isalnum())[:15] + ".json")
    keep.write_text(json.dumps(marker, indent=2, default=str), encoding="utf-8")
    os.remove(p)
    return marker


def holder():
    """Current lease content if its owner is alive, else None (stale or absent)."""
    data = read_json(LEASE)
    if data and ownership.alive(data.get("owner")):
        return data
    return None


def acquire(purpose, owner=None, path=LEASE):
    """Take the lease for owner (default: this process). Replaces only a stale lease.
    Refuses (RecoveryRequired) while a recovery barrier exists, even when the lease itself is stale or absent."""
    ensure_state()
    marker = recovery_required(path)
    if marker is not None:
        raise RecoveryRequired(marker)
    owner = owner or ownership.me()
    record = {"purpose": purpose, "owner": owner, "acquired": utc()}
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            current = read_json(path)
            if current and ownership.alive(current.get("owner")):
                if current["owner"] == owner:
                    return current
                raise LeaseBusy(current)
            try:  # stale: its owner is gone
                os.remove(path)
            except FileNotFoundError:
                pass
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(record, f, indent=2)
        return record
    raise LeaseBusy(read_json(path) or {"purpose": "unknown"})


def transfer(new_owner, purpose=None, path=LEASE):
    """Hand our lease to another owner record (used when a launcher spawns the daemon)."""
    current = read_json(path)
    if not current or current.get("owner") != ownership.me():
        raise RuntimeError("cannot transfer a lease this process does not hold")
    current.update(owner=new_owner, purpose=purpose or current["purpose"], transferred=utc())
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(current, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return current


def release(owner=None, path=LEASE):
    """Remove the lease only if owner (default: this process) holds it."""
    owner = owner or ownership.me()
    current = read_json(path)
    if current and current.get("owner") == owner:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        return True
    return False


def clear_stale(path=LEASE):
    current = read_json(path)
    if current and not ownership.alive(current.get("owner")):
        os.remove(path)
        return current
    return None
