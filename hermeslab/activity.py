"""Session activity: who is using the live inference session, and is the engine actually working.

The daemon's idle timer used to read only the session.activity file's mtime. Interactive Hermes never touched
it and one blocking request touched it only at its start, so working sessions were stopped as "idle for 20.0
min" (2026-12-05 22:46 session: busy until 23:11:09, stopped 23:11:41; 2026-12-06 02:17 session: busy without
a break from 02:18:27, stopped 02:38:33 with the engine reading ~2.2 GB/s at 100 % GPU).

Activity sources, combined by idle_decision():
1. session.activity mtime (chat(), run_agent() and session reuse touch it).
2. Engine busy: owned engine processes reading >= ENGINE_BUSY_READ_MIB_S from storage. Evidence: the 1,142
   serve samples of those two sessions were exactly 0 MiB/s when idle and >= 32 MiB/s while generating
   (987 of them >= 256 MiB/s); nothing in between. Experts stream from the SSD on every decode step.
3. Client records in state/clients/: one per live client (an interactive Hermes, a blocking request), bound to
   one session (the daemon's owner record and receipt dir) and to its client process (owner record), and
   refreshed by a heartbeat thread in that process. A record whose owner died or whose session is gone is
   deleted by the daemon. A live client with in_request (a blocking request in flight, until its own
   deadline) holds the session; otherwise its last_activity (progress the client observed) counts.

Explicit stop, the resource supervisor and the maximum lifetime are checked before idle and always win.
"""
from contextlib import contextmanager
import hashlib
import json
import logging
import msvcrt
import os
import threading
import time
import uuid

from . import lease, ownership
from .paths import SESSION_STOP, STATE, write_json

CLIENTS = STATE / "clients"
HEARTBEAT_S = 30.0          # same cadence run_agent already uses for session.activity
CLIENT_STALE_S = 120.0      # four missed heartbeats: the client is hung or gone
CHECK_S = 5.0               # how often a client looks at the session (prompt loss detection)
ENGINE_BUSY_READ_MIB_S = 32.0
LOG = logging.getLogger(__name__)


def _retry_sharing(operation, *args, **kwargs):
    for attempt in range(4):
        try:
            return operation(*args, **kwargs)
        except PermissionError:
            if attempt == 3:
                raise
            time.sleep(0.02)


def _remove_record(path):
    try:
        _retry_sharing(path.unlink, missing_ok=True)
    except OSError:
        LOG.warning("Could not remove activity record %s", path, exc_info=True)


@contextmanager
def client_gate(folder=None):
    """Serialize registration with implicit session shutdown across Windows processes."""
    folder = CLIENTS if folder is None else folder
    # Keep the file in place. Windows releases the byte lock when the handle closes.
    try:
        folder.mkdir(parents=True, exist_ok=True)
        lock = (folder / "registration.lock").open("a+b")
    except OSError:
        yield False
        return
    with lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            yield False
        else:
            yield True


def session_key(s):
    """What binds a client to one inference session: the daemon's owner record and receipt dir."""
    if not s:
        return None
    return {"daemon": s.get("daemon"), "receipt_dir": s.get("receipt_dir")}


def same_session(a, b):
    return (isinstance(a, dict) and isinstance(b, dict) and bool(a and b)
            and a.get("receipt_dir") == b.get("receipt_dir") and a.get("daemon") == b.get("daemon"))


def stop_path(s):
    """Alternate daemons have separate stop files, including across PID reuse."""
    key = json.dumps(session_key(s), sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return SESSION_STOP.with_name(f"{SESSION_STOP.name}-{digest}")


def request_stop(s):
    _retry_sharing(stop_path(s).touch)


def stop_requested(s, *, strict=False):
    if strict:
        try:
            stop_path(s).stat()
        except FileNotFoundError:
            return False
        return True
    try:
        return stop_path(s).is_file()
    except OSError:
        # A temporarily unreadable marker is checked again on the next poll.
        return False


def clear_stop(s):
    _remove_record(stop_path(s))


class EngineActivity:
    """Turns the cumulative engine read counter (EngineMeter engine_read_gib) into a last-busy time."""

    def __init__(self, threshold_mib_s=ENGINE_BUSY_READ_MIB_S):
        self.threshold = threshold_mib_s
        self.prev = None
        self.last_busy = None
        self.last_quiet = None   # end of the latest measured interval with no engine work
        self.rate_mib_s = None

    def observe(self, read_gib, now):
        if read_gib is None:
            return self.rate_mib_s
        if self.prev is not None and now > self.prev[1]:
            delta = max(read_gib - self.prev[0], 0.0)  # an engine process restart resets its counter
            self.rate_mib_s = delta * 1024 / (now - self.prev[1])
            if self.rate_mib_s >= self.threshold:
                self.last_busy = now
            else:
                self.last_quiet = now
        self.prev = (read_gib, now)
        return self.rate_mib_s


def live_clients(s, now=None, stale_s=None, clean=True, alive=ownership.alive, folder=None):
    """Live client records of session s. Deletes records whose owner process is gone or whose session is not s
    (only one session exists at a time, so another session's record is stale). A record with a stale
    heartbeat but a live owner is ignored, not deleted: the owner may be blocked and resume."""
    folder = folder or CLIENTS
    stale_s = CLIENT_STALE_S if stale_s is None else stale_s
    now = time.time() if now is None else now
    key = session_key(s)
    out = []
    try:
        records = list(folder.iterdir())
    except FileNotFoundError:
        return out
    for p in records:
        if p.suffix != ".json":
            continue
        try:
            rec = json.loads(_retry_sharing(p.read_text, encoding="utf-8-sig"))
        except FileNotFoundError:
            continue
        if not isinstance(rec, dict):
            raise ValueError(f"invalid activity record: {p}")
        dead = not alive(rec.get("owner")) or (rec.get("child") and not alive(rec["child"]))
        if dead or not same_session(rec.get("session"), key):
            if clean:
                _remove_record(p)
            continue
        if now - rec.get("heartbeat", 0) > stale_s:
            continue
        out.append(rec)
    return out


def idle_decision(now, idle_timeout_s, activity_mtime=None, engine_last_busy=None, clients=()):
    """Pure. Returns {stop, idle_s, source, holds, reason}. holds: live clients with a request in flight."""
    holds = [c for c in clients if c.get("in_request") and (c.get("deadline") is None or now <= c["deadline"])]
    sources = {"session.activity": activity_mtime, "engine busy": engine_last_busy}
    for c in clients:
        if c.get("last_activity"):
            name = f"client {c.get('kind')} {c.get('id')}"
            sources[name] = c["last_activity"]
    known = {k: v for k, v in sources.items() if v is not None}
    source, last = max(known.items(), key=lambda kv: kv[1]) if known else (None, None)
    idle = 0.0 if last is None else max(now - last, 0.0)
    base = {"idle_s": round(idle, 1), "source": source, "holds": [c.get("id") for c in holds],
            "clients": len(clients)}
    if holds:
        return {**base, "stop": False, "reason": f"{len(holds)} request(s) in flight"}
    if last is None:
        return {**base, "stop": False, "reason": "no activity record yet"}
    if idle > idle_timeout_s:
        return {**base, "stop": True, "reason": f"idle for {idle / 60:.1f} min (last activity: {source})"}
    return {**base, "stop": False, "reason": f"active {idle:.0f} s ago ({source})"}


class Client:
    """Register this process as a client of session s until stop() / the with-block ends.

    probe(): called every heartbeat; True means the client made progress (counts as activity).
    in_request: a blocking request is in flight; holds the session until deadline_s from now.
    session_now(): the current session state (default session.current); when it is no longer the same ready
    session, heartbeats stop, the record is removed and on_lost(state) is called once.
    reattach(state) -> bool: optional. After a loss the client keeps watching; when a different session is
    ready and reattach(state) accepts it (for an interactive Hermes: same endpoint, model and context), the
    client registers with that session under the registration gate and calls on_attach(state). Without it,
    a client that outlives its session (a Hermes left open across a restart) would never be seen again and its
    long tool runs could not keep the new session alive (P0-1, 2026-12-06).
    """

    def __init__(self, s, kind, probe=None, in_request=False, deadline_s=None, child=None, on_lost=None,
                 heartbeat_s=None, check_s=None, session_now=None, folder=None, reattach=None, on_attach=None):
        self.id = f"{kind}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        self.folder = folder or CLIENTS
        self.path = self.folder / f"{self.id}.json"
        self.key = session_key(s)
        self.probe, self.on_lost = probe, on_lost
        self.reattach, self.on_attach = reattach, on_attach
        heartbeat_s = HEARTBEAT_S if heartbeat_s is None else heartbeat_s
        check_s = CHECK_S if check_s is None else check_s
        self.heartbeat_s, self.check_s = heartbeat_s, min(check_s, heartbeat_s)
        if session_now is None:
            from . import session as _session
            session_now = lambda: _session.current(strict=True)
        self.session_now = session_now
        now = time.time()
        self.rec = {"schema": 1, "id": self.id, "kind": kind, "session": self.key, "owner": ownership.me(),
                    "child": child, "started": now, "heartbeat": now, "last_activity": now,
                    "in_request": bool(in_request), "deadline": now + deadline_s if deadline_s else None}
        self.lost = None
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        with client_gate(self.folder) as acquired:
            if not acquired:
                raise RuntimeError("Session registration is busy. Retry after the current session transition.")
            ok, _ = self._session_ok()
            if not ok:
                raise RuntimeError("The session changed before the client could attach. Retry with the ready session.")
            _retry_sharing(write_json, self.path, self.rec)
        self._thread = threading.Thread(target=self._run, name=f"heartbeat-{self.id}", daemon=True)
        self._thread.start()
        return self

    def _session_ok(self):
        s = self.session_now()
        if s and s.get("status") == "ready" and same_session(session_key(s), self.key):
            return True, s
        return False, s

    def _run(self):
        while not self._stop.is_set():
            self._serve()
            if self.lost is None or self.reattach is None or not self._wait_reattach():
                return

    def _serve(self):
        """Heartbeat the current session until it is lost or the client stops."""
        last_beat = time.monotonic()
        while not self._stop.wait(self.check_s):
            try:
                ok, s = self._session_ok()
            except (OSError, ValueError):
                continue  # An unreadable session record does not prove the session has stopped.
            if not ok:
                self.lost = s or {"status": "missing"}
                _remove_record(self.path)
                if self.on_lost:
                    try:
                        self.on_lost(self.lost)
                    except Exception:  # noqa: BLE001 - reporting must not kill the client
                        pass
                return
            if time.monotonic() - last_beat < self.heartbeat_s:
                continue
            now = time.time()
            try:
                if self.probe and self.probe():
                    self.rec["last_activity"] = now
            except Exception:  # noqa: BLE001 - a failing probe only loses that activity signal
                pass
            self.rec["heartbeat"] = now
            try:
                _retry_sharing(write_json, self.path, self.rec)
            except OSError:
                continue  # Try again at the next session check.
            last_beat = time.monotonic()

    def _wait_reattach(self):
        """After a loss: True once registered with a new, accepted ready session; False when the client stops."""
        while not self._stop.wait(self.check_s):
            try:
                s = self.session_now()
                if not (s and s.get("status") == "ready") or same_session(session_key(s), self.key):
                    continue
                with client_gate(self.folder) as acquired:
                    if not acquired:
                        continue  # A session transition is in progress; look again.
                    if self._stop.is_set():
                        return False
                    latest = self._reattach_snapshot(s)
                    if self._stop.is_set():
                        return False
                    if latest is None:
                        continue
                    now = time.time()
                    rec = {**self.rec, "session": session_key(latest), "heartbeat": now, "last_activity": now,
                           "in_request": False, "deadline": None}
                    registered = False
                    try:
                        _retry_sharing(write_json, self.path, rec)
                        # Explicit stops and daemon shutdown can occur outside the registration gate.
                        latest = self._reattach_snapshot(latest)
                        if self._stop.is_set():
                            return False
                        if latest is None:
                            continue
                        self.rec, self.key = rec, rec["session"]
                        registered = True
                    finally:
                        if not registered:
                            _remove_record(self.path)
            except (OSError, ValueError):
                continue
            except Exception:  # noqa: BLE001 - a failing compatibility check means: do not attach
                continue
            self.lost = None
            if self.on_attach:
                try:
                    self.on_attach(latest)
                except Exception:  # noqa: BLE001 - reporting must not kill the client
                    pass
            return True
        return False

    def _reattach_snapshot(self, candidate):
        latest = self.session_now()
        if (latest and latest.get("status") == "ready"
                and same_session(latest, candidate) and not same_session(latest, self.key)
                and isinstance(latest.get("receipt_dir"), str) and latest["receipt_dir"]
                and ownership.alive(latest.get("daemon"))
                and ownership.alive(self.rec.get("child"))
                and lease.owns_session(latest) and self.reattach(latest)
                and not stop_requested(latest, strict=True)):
            return latest
        return None

    def stop(self):
        """End heartbeats and remove the record. The client's last activity is folded into session.activity
        (same session only), so leaving Hermes starts the normal idle window instead of ending it at once."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=self.check_s + 5)
        _remove_record(self.path)
        if self.lost is None:
            try:
                ok, _ = self._session_ok()
                if ok:
                    from .paths import SESSION_ACTIVITY
                    last = self.rec["last_activity"]
                    current = SESSION_ACTIVITY.stat().st_mtime if SESSION_ACTIVITY.exists() else 0.0
                    if last > current:  # only ever move it forward
                        SESSION_ACTIVITY.touch()
                        os.utime(SESSION_ACTIVITY, (last, last))
            except (OSError, ValueError):
                pass

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False


def describe(records):
    return [{k: r.get(k) for k in ("id", "kind", "in_request", "heartbeat", "last_activity")} for r in records]


def dump(s):
    """For status output."""
    try:
        return json.dumps(describe(live_clients(s, clean=False)))
    except (OSError, AttributeError, TypeError, ValueError):
        return json.dumps({"error": "activity registry unavailable"})
