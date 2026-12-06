"""Machine-wide inference ownership and durable operator recovery on Windows."""
from contextlib import contextmanager
import hashlib
import json
import math
import msvcrt
import os
from pathlib import Path
import tempfile
import time

import psutil

from . import ownership
from .paths import DEFAULT_PORT, ROOT, utc


class LeaseBusy(RuntimeError):
    def __init__(self, holder):
        super().__init__(f"inference lease held by {holder.get('purpose')} (pid {holder.get('owner', {}).get('pid')}, "
                         f"since {holder.get('acquired')})")
        self.holder = holder


class RecoveryRequired(LeaseBusy):
    """The authority is uncertain or a previous run could not prove its cleanup."""

    def __init__(self, marker):
        RuntimeError.__init__(self, f"inference recovery required: {marker.get('reason')} "
                                    f"(run {marker.get('run')}); inspect with scripts/Clear-InferenceRecovery.py")
        self.holder = self.marker = marker


class RecoveryWriteFailed(RuntimeError):
    def __init__(self, attempted):
        self.attempted = tuple(attempted)
        super().__init__(f"could not persist recovery at {self.attempted!r}")


def _location(path):
    if path is not None:
        return Path(path)
    if os.environ.get("ATHENA_LEASE_DIR"):
        return Path(os.environ["ATHENA_LEASE_DIR"]) / "lease.json"
    if os.environ.get("HERMESLAB_STATE"):
        return Path(os.environ["HERMESLAB_STATE"]) / "lease.json"
    return Path(os.environ["ProgramData"]) / "Athena" / "inference" / "lease.json"


def _legacy_locations():
    """Locate legacy records in this checkout and the worktrees registered in its Git metadata."""
    git = ROOT / ".git"
    try:
        pointer = git.read_text(encoding="utf-8").strip()
    except FileNotFoundError:  # source archive
        return [ROOT / "state" / "lease.json"]
    except PermissionError:
        if not git.is_dir():
            raise
        common = git
    except IsADirectoryError:
        common = git
    else:
        prefix = "gitdir: "
        if not pointer.startswith(prefix):
            raise ValueError(f"invalid Git worktree pointer: {git}")
        metadata = (ROOT / pointer[len(prefix):]).resolve()
        common = (metadata / (metadata / "commondir").read_text(encoding="utf-8").strip()).resolve()
    roots = {ROOT, common.parent}
    try:
        entries = list((common / "worktrees").iterdir())
    except FileNotFoundError:
        entries = []
    for entry in entries:
        try:
            checkout_git = Path((entry / "gitdir").read_text(encoding="utf-8").strip())
        except FileNotFoundError:  # concurrent worktree removal
            continue
        if checkout_git.is_absolute():
            roots.add(checkout_git.parent)
    return [root / "state" / "lease.json" for root in sorted(roots)]


def _isolated(path):
    return path is not None or bool(os.environ.get("ATHENA_LEASE_DIR") or os.environ.get("HERMESLAB_STATE"))


def _lease_paths(path):
    primary = _location(path)
    if _isolated(path):
        return [primary]
    return list(dict.fromkeys([primary, *_legacy_locations()]))


def recovery_path(path=None):
    return _location(path).with_name("recovery-required.json")


def _fallback(path):
    return path.parent / "recovery-fallback" / "recovery-required.json"


def _marker_paths(paths):
    return [recovery_path(paths[0]), _fallback(paths[0]), *(recovery_path(p) for p in paths[1:])]


@contextmanager
def _locked(path):
    lock = _location(path).with_suffix(".lock")
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        handle = lock.open("a+b")
    except OSError as e:
        raise RecoveryRequired({"reason": f"cannot open inference authority {lock}: {e}"}) from e
    with handle:
        for attempt in range(50):
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as e:
                if attempt == 49:
                    raise LeaseBusy({"purpose": f"authority lock unavailable ({lock})"}) from e
                time.sleep(0.02)
        yield


def _read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(value, dict) and value:
            return value, False
    except FileNotFoundError:
        return None, False
    except (OSError, ValueError):
        pass
    return {"reason": f"unreadable inference record: {path}"}, True


def _atomic_write(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}-", suffix=".tmp", delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            json.dump(record, stream, indent=2, default=str)
            stream.flush()
            os.fsync(stream.fileno())
        _retry_sharing(os.replace, tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _retry_sharing(operation, *args):
    for attempt in range(5):
        try:
            return operation(*args)
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.02)


def _valid_owner(owner):
    return (isinstance(owner, dict) and type(owner.get("pid")) is int and owner["pid"] > 0
            and type(owner.get("create_time")) in (int, float) and math.isfinite(owner["create_time"])
            and isinstance(owner.get("name"), str) and bool(owner["name"]))


def _owner_state(record):
    owner = record.get("owner")
    if not _valid_owner(owner):
        return "unknown"
    try:
        observed = ownership.identity(psutil.Process(owner["pid"]))
        return "holder" if all(observed[key] == owner[key] for key in observed) else "stale"
    except psutil.NoSuchProcess:
        return "stale"
    except psutil.Error:
        return "unknown"


def _records(paths):
    holders, stale, unknown = [], [], []
    for path in paths:
        record, corrupt = _read(path)
        if record is None:
            continue
        state = "unknown" if corrupt else _owner_state(record)
        {"holder": holders, "stale": stale, "unknown": unknown}[state].append((path, record))
    return holders, stale, unknown


def _barriers(paths):
    markers = []
    for path in _marker_paths(paths):
        marker, corrupt = _read(path)
        if marker is not None:
            processes = marker.get("processes", [])
            if (not isinstance(marker.get("reason"), str) or not isinstance(processes, list)
                    or any(not _valid_owner(owner) for owner in processes)):
                corrupt = True
            markers.append((path, marker, corrupt))
    return markers


def _recovery_token(barriers, stale, unknown):
    evidence = [*barriers, *stale, *unknown]
    payload = json.dumps(evidence, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest() if evidence else None


def inspect(path=None):
    """Read-only snapshot. Only acquire() can grant permission to start."""
    paths = _lease_paths(path)
    holders, stale, unknown = _records(paths)
    barriers = _barriers(paths)
    return {"path": paths[0], "holder": holders[0][1] if holders else None, "stale": bool(stale or unknown),
            "barrier": barriers[0][1] if barriers else None,
            "barrier_corrupt": any(corrupt for _, _, corrupt in barriers),
            "owner_unknown": bool(unknown),
            "barriers": barriers, "stale_records": [record for _, record in stale],
            "recovery_token": _recovery_token(barriers, stale, unknown),
            "locations": tuple([*paths, *_marker_paths(paths)])}


def holder(path=None):
    return inspect(path)["holder"]


def owns_session(session):
    """Check the current authority for attachment to an already running session."""
    paths = _lease_paths(None)
    holders, stale, unknown = _records(paths)
    if stale or unknown or _barriers(paths) or len(holders) != 1:
        return False
    path, record = holders[0]
    port = session.get("port")
    return (path == paths[0] and record["owner"] == session.get("daemon")
            and record.get("purpose") == f"session:{session['model']}"
            and type(port) is int and 0 < port <= 65535
            and record.get("ports") == [port])


def recovery_required(path=None):
    return inspect(path)["barrier"]


def acquire(purpose, owner=None, path=None, port=None):
    """Take the authority under the same lock used to publish and clear recovery."""
    owner = owner or ownership.me()
    if not _valid_owner(owner):
        raise ValueError("invalid inference lease owner")
    with _locked(path):
        paths = _lease_paths(path)
        barriers = _barriers(paths)
        if barriers:
            raise RecoveryRequired(barriers[0][1])
        holders, stale, unknown = _records(paths)
        if unknown or stale:
            blocked, _ = (unknown or stale)[0]
            raise RecoveryRequired({"reason": f"stale or unverified inference owner at {blocked}"})
        if holders:
            if len(holders) == 1 and holders[0][0] == paths[0] and holders[0][1]["owner"] == owner:
                return holders[0][1]
            raise LeaseBusy(holders[0][1])
        if _owner_state({"owner": owner}) != "holder":
            raise RecoveryRequired({"reason": "the proposed lease owner could not be verified"})
        state = Path(os.environ["HERMESLAB_STATE"]) if os.environ.get("HERMESLAB_STATE") else ROOT / "state"
        record = {"purpose": purpose, "owner": owner, "acquired": utc(),
                  "ports": _ports([port]) if port is not None else [],
                  "origin": {"checkout": str(ROOT.resolve()),
                             "session_path": str((state / "session.json").resolve()) if _is_session(purpose) else None}}
        _atomic_write(paths[0], record)
        return record


def transfer(new_owner, purpose=None, path=None):
    """Hand ownership to a verified process while holding the authority lock."""
    with _locked(path):
        lease_file = _location(path)
        current, corrupt = _read(lease_file)
        if corrupt or not current or current.get("owner") != ownership.me():
            raise RuntimeError("cannot transfer a lease this process does not hold")
        if _owner_state({"owner": new_owner}) != "holder":
            raise RuntimeError("cannot transfer inference ownership to an unverified process")
        barriers = _barriers(_lease_paths(path))
        if barriers:
            raise RecoveryRequired(barriers[0][1])
        current.update(owner=new_owner, purpose=purpose or current["purpose"], transferred=utc())
        _atomic_write(lease_file, current)
        return current


def release(owner=None, path=None):
    """Remove the authoritative lease only when this owner still holds it."""
    owner = owner or ownership.me()
    with _locked(path):
        lease_file = _location(path)
        current, corrupt = _read(lease_file)
        if corrupt or not current or current.get("owner") != owner:
            return False
        _retry_sharing(lease_file.unlink)
        return True


def _ports(ports):
    result = sorted(set(ports))
    if any(type(p) is not int or not 0 < p <= 65535 for p in result):
        raise ValueError("invalid recovery port in inference record")
    return result


def _record_ports(record):
    return _ports(record.get("ports", []))


def require_recovery(reason, run=None, processes=(), details=None, path=None):
    """Persist a barrier with an independent location and preserve any prior evidence."""
    attempted = []
    lease_file = _location(path)
    try:
        with _locked(path):
            current, corrupt = _read(lease_file)
            ports = _record_ports(current) if current and not corrupt else []
            event = {"created": utc(), "reason": reason, "run": str(run) if run else None, "details": details,
                     "writer": ownership.me(), "lease_owner": current.get("owner") if current and not corrupt else None}
            records = list(processes)
            for target in (recovery_path(lease_file), _fallback(lease_file)):
                try:
                    old, corrupt = _read(target)
                    if corrupt:
                        raise ValueError("existing record is unreadable")
                    marker = dict(old or event)
                    marker["processes"] = [*(marker.get("processes") or []), *records]
                    marker["events"] = [*(marker.get("events") or []), event]
                    marker["ports"] = _ports([*_record_ports(marker), *ports])
                    _atomic_write(target, marker)
                    return {**marker, "path": str(target)}
                except (OSError, ValueError, TypeError) as e:
                    attempted.append((str(target), repr(e)))
    except (OSError, LeaseBusy, ValueError, TypeError) as e:
        attempted.append((str(lease_file), repr(e)))
    raise RecoveryWriteFailed(attempted)


def _verify_quiet(records, owners, alive_fn, engines_fn, port_free_fn, port):
    from .engine import engines_running, port_free
    running = (engines_fn or engines_running)()
    surviving = [r["pid"] for r in owners if alive_fn(r)]
    ports = {DEFAULT_PORT, port} if port is not None else {DEFAULT_PORT}
    for record in records:
        ports.update(_record_ports(record))
    busy = [p for p in sorted(ports) if not (port_free_fn or port_free)(p)]
    if surviving or running or busy:
        raise RuntimeError(f"inference recovery kept: surviving processes {surviving}, engines {running}, "
                           f"busy ports {busy}")


def _is_session(purpose):
    return isinstance(purpose, str) and purpose.startswith("session:")


def _origin_session(lease_file, record, primary, override):
    origin = record.get("origin")
    if origin is None and lease_file != primary:
        return lease_file.with_name("session.json")  # Checkout-relative migration record.
    if isinstance(origin, dict):
        checkout, session_path = origin.get("checkout"), origin.get("session_path")
        if isinstance(checkout, str) and Path(checkout).is_absolute():
            if isinstance(session_path, str):
                session_path = Path(session_path)
                expected = Path(checkout) / "state" / "session.json"
                if (session_path.is_absolute() and session_path.name == "session.json"
                        and (override or session_path == expected)):
                    return session_path
    raise RuntimeError(f"recovery kept: unverified originating session for {lease_file}")


def _stale_session_owners(stale, barriers, paths, override):
    """Read the origin under the authority lock; the caller's session path cannot substitute for it."""
    owners, ports = [], []
    for lease_file, record in stale:
        purpose = record.get("purpose")
        if not _is_session(purpose):
            # Isolated authorities also support generic fixture leases.
            if override and not (isinstance(purpose, str) and purpose.startswith(("bench:", "canary:"))):
                continue
            if not any(isinstance(event, dict) and event.get("lease_owner") == record["owner"]
                       and event.get("writer") == record["owner"]
                       for _, marker, corrupt in barriers if not corrupt for event in (marker.get("events") or [])):
                raise RuntimeError(f"recovery kept: no owner-linked recovery evidence for {lease_file}")
            continue
        source = _origin_session(lease_file, record, paths[0], override)
        state, corrupt = _read(source)
        if corrupt or not state or state.get("daemon") != record["owner"]:
            raise RuntimeError(f"recovery kept: originating session missing, unreadable or mismatched at {source}")
        port = state.get("port")
        if type(port) is not int or not 0 < port <= 65535 or (record.get("ports") and port not in record["ports"]):
            raise RuntimeError(f"recovery kept: originating session port is unverified at {source}")
        ports.append({"ports": [port]})
        children = state.get("engine_processes")
        if not isinstance(children, list) or any(not _valid_owner(owner) for owner in children):
            raise RuntimeError(f"recovery kept: originating process identities are unverified at {source}")
        if not children and not (state.get("status") in ("stopped", "failed") and state.get("cleanup_ok") is True):
            raise RuntimeError(f"recovery kept: originating session has no process or cleanup evidence at {source}")
        owners.extend(children)
    return owners, ports


def _read_session_owners(session_path):
    if session_path is None:
        return [], []
    state, corrupt = _read(session_path)
    if corrupt:
        raise RuntimeError("recovery kept: session state is unreadable")
    if not state:
        return [], []
    if state.get("status") in ("stopped", "failed") and state.get("cleanup_ok") is True:
        # The daemon may still be flushing its private receipt after handing off.
        return [], [{"ports": [state["port"]]}] if state.get("port") else []
    owners = [owner for owner in [state.get("daemon"), *(state.get("engine_processes") or [])] if owner]
    if any(not _valid_owner(owner) for owner in owners):
        raise RuntimeError("recovery kept: session process identity is unreadable")
    return owners, [{"ports": [state["port"]]}] if state.get("port") else []


def clear_recovery(path=None, alive_fn=None, engines_fn=None, port_free_fn=None, *,
                   inspected=None, session_path=None, port=None):
    """Archive and clear recognized barriers only after checking live processes and ports."""
    with _locked(path):
        paths = _lease_paths(path)
        barriers = _barriers(paths)
        if not barriers:
            return None
        holders, stale, unknown = _records(paths)
        if inspected is not None and inspected != _recovery_token(barriers, stale, unknown):
            raise RuntimeError("inspection token changed; inspect the current recovery state again")
        if holders or unknown or any(corrupt for _, _, corrupt in barriers):
            raise RuntimeError("recovery kept: active owner or unreadable authority requires operator inspection")
        records = [marker for _, marker, _ in barriers]
        origin_owners, origin_ports = _stale_session_owners(stale, barriers, paths, _isolated(path))
        session_owners, session_record = _read_session_owners(session_path)
        _verify_quiet([*records, *origin_ports, *session_record, *(record for _, record in stale)],
                      [*origin_owners, *session_owners, *(owner for marker in records for owner in marker.get("processes", []))],
                      alive_fn or (lambda owner: _owner_state({"owner": owner}) != "stale"),
                      engines_fn, port_free_fn, port)
        for lease_file, _ in stale:
            _retry_sharing(lease_file.unlink)
        cleared = utc()
        for marker_path, marker, _ in barriers:
            archive = marker_path.with_name(f"recovery-cleared-{time.time_ns()}.json")
            _atomic_write(archive, {**marker, "cleared": cleared})
            _retry_sharing(marker_path.unlink)
        return {**records[0], "cleared": cleared}


def clear_stale(path=None, engines_fn=None, port_free_fn=None, *, inspected=None, session_path=None,
                alive_fn=None, port=None):
    """Explicitly clear verified stale owners; active or unreadable ownership is preserved."""
    with _locked(path):
        paths = _lease_paths(path)
        holders, stale, unknown = _records(paths)
        barriers = _barriers(paths)
        if inspected is not None and inspected != _recovery_token(barriers, stale, unknown):
            raise RuntimeError("inspection token changed; inspect the current recovery state again")
        if not stale or holders or unknown:
            return None
        origin_owners, origin_ports = _stale_session_owners(stale, barriers, paths, _isolated(path))
        owners, session_record = _read_session_owners(session_path)
        _verify_quiet([*origin_ports, *session_record, *(record for _, record in stale)], [*origin_owners, *owners],
                      alive_fn or (lambda owner: _owner_state({"owner": owner}) != "stale"),
                      engines_fn, port_free_fn, port)
        for lease_file, _ in stale:
            _retry_sharing(lease_file.unlink)
        return stale[0][1]
