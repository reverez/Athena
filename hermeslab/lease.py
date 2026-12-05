"""Exclusive inference lease so sessions and benchmarks never overlap on this machine."""
import json
import os

from . import ownership
from .paths import LEASE, ensure_state, read_json, utc


class LeaseBusy(RuntimeError):
    def __init__(self, holder):
        super().__init__(f"inference lease held by {holder.get('purpose')} (pid {holder.get('owner', {}).get('pid')}, "
                         f"since {holder.get('acquired')})")
        self.holder = holder


def holder():
    """Current lease content if its owner is alive, else None (stale or absent)."""
    data = read_json(LEASE)
    if data and ownership.alive(data.get("owner")):
        return data
    return None


def acquire(purpose, owner=None, path=LEASE):
    """Take the lease for owner (default: this process). Replaces only a stale lease."""
    ensure_state()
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
