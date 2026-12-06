"""Fixed locations. Everything the runtime writes stays inside Hermes-Lab/state."""
import datetime
import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ["HERMESLAB_STATE"]) if os.environ.get("HERMESLAB_STATE") else ROOT / "state"  # tests only
TASKS = STATE / "tasks"
# Reviewed verifiers are held out of the task tree, so an agent working in state/tasks/<id>/workspace cannot reach
# them by a relative path. Same-user access is still possible: this is not a security boundary (issue #11).
HELD_OUT = ((STATE.parent / (STATE.name + "-held-out")) if os.environ.get("HERMESLAB_STATE")
            else Path(os.environ.get("LOCALAPPDATA") or (ROOT / "state")) / "Athena" / "held-out")
SESSIONS = STATE / "sessions"
SESSION = STATE / "session.json"
SESSION_STOP = STATE / "session.stop"
SESSION_ACTIVITY = STATE / "session.activity"
LEASE = STATE / "lease.json"
REGISTRY = ROOT / "config" / "model-registry.json"
STRATA_RUNTIME = ROOT / "runtimes" / "strata-0.2.24"
PYTHON = STRATA_RUNTIME / "control" / "python" / "python.exe"
SCRIPTS = ROOT / "scripts"
DEFAULT_PORT = 18080

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")


def ensure_state():
    for d in (STATE, TASKS, SESSIONS):
        d.mkdir(parents=True, exist_ok=True)


REPLACE_ATTEMPTS = 6
REPLACE_BACKOFF_S = 0.02


def write_json(path: Path, obj):
    """Atomic replace so readers never see a half-written file.

    On Windows a replace fails with a sharing violation (PermissionError) while another thread or process
    has the target open, and status readers and interactive clients poll session.json. The replace is
    retried briefly (0.3 s in all) before the error is raised; other errors are raised at once. The
    temporary file is per thread, so two threads writing the same file never share it, and it is removed
    when the replace finally fails.
    """
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    try:
        for attempt in range(REPLACE_ATTEMPTS):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == REPLACE_ATTEMPTS - 1:
                    raise
                time.sleep(REPLACE_BACKOFF_S * (attempt + 1))
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default
