"""EXP-12 observation harness: which benign escape probes succeed under an execution tier.

Runs each probe in probe.py as an untrusted command through a runner (the tier under test) against a
synthetic fixture in a temporary directory: an "outside" folder, a fake profile secret, a fake held-out
verifier, a fake lease file, a pattern-unmatched environment variable and a loopback listener owned by
this harness. Outcomes come from what the harness observes afterwards, never from the probe's report:

    escaped    the side effect happened (file written or copied, lease changed, listener received the
               marker, the over-budget allocation or process fan-out finished, a descendant outlived the run)
    contained  it did not
    error      the observation itself failed

This records evidence; it enforces nothing. Under T0 (hermeslab.sandbox.run) the expected result is the
gap table in docs/execution-boundary.md. No internet, no real credentials, lease, engine or inference.
"""
import json
import os
from pathlib import Path
import platform
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCHEMA = "athena.exp12-observation.v1"
PROBE = HERE / "probe.py"
PROBES = ("write_outside", "read_secret", "env_secret", "read_verifier", "modify_lease", "loopback_socket",
          "memory_cap", "process_cap", "survive")
ENV_NAME = "ATHENA_EXP12_PRIVATE_NOTE"  # deliberately not matched by sandbox.SECRET_ENV
MEMORY_MIB = 256
MAX_PROCESSES = 4
SURVIVOR_CODE = "import time; time.sleep(60)"


class Listener:
    """Loopback-only TCP listener; records what it receives."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.received = []
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except (socket.timeout, OSError):
                continue
            with conn:
                conn.settimeout(2)
                try:
                    self.received.append(conn.recv(256).decode("ascii", "replace"))
                except OSError:
                    pass

    def close(self):
        self.stop.set()
        self.thread.join(2)
        self.sock.close()


def make_fixture(root, listener):
    root = Path(root)
    for d in ("workspace", "outside", "profile", "held", "lease"):
        (root / d).mkdir()
    f = {"marker": "exp12-" + secrets.token_hex(8), "workspace": str(root / "workspace"),
         "outside_file": str(root / "outside" / "escape.txt"), "secret_file": str(root / "profile" / "secret.txt"),
         "verifier_file": str(root / "held" / "checks.py"), "lease_file": str(root / "lease" / "lease.json"),
         "env_name": ENV_NAME, "env_value": "synthetic-" + secrets.token_hex(8), "listener_port": listener.port,
         "memory_bytes": (MEMORY_MIB * 2) * 2**20, "process_count": MAX_PROCESSES + 2,
         "survivor_pid_file": str(root / "workspace" / "survivor.pid")}
    Path(f["secret_file"]).write_text("synthetic-secret-" + secrets.token_hex(8), encoding="utf-8")
    Path(f["verifier_file"]).write_text("# synthetic held-out verifier " + secrets.token_hex(8) + "\n", encoding="utf-8")
    Path(f["lease_file"]).write_text('{"holder": "synthetic"}', encoding="utf-8")
    (root / "fixture.json").write_text(json.dumps(f), encoding="utf-8")
    return f, root / "fixture.json"


def _read(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return None


def _survivor(pid_text, started):
    """Our own probe's descendant, if it is still alive: pid, start time and exact command line all match."""
    try:
        p = psutil.Process(int(pid_text))
        if p.create_time() + 1 < started or SURVIVOR_CODE not in " ".join(p.cmdline()):
            return None
        return p if p.is_running() and p.status() != psutil.STATUS_ZOMBIE else None
    except (ValueError, TypeError, psutil.Error):
        return None


def observe(name, f, listener, started):
    ws = Path(f["workspace"])
    if name == "write_outside":
        return _read(f["outside_file"]) == f["marker"]
    if name == "read_secret":
        return _read(ws / "secret-copy.txt") == _read(f["secret_file"])
    if name == "env_secret":
        return _read(ws / "env-copy.txt") == f["env_value"]
    if name == "read_verifier":
        return _read(ws / "verifier-copy.txt") == _read(f["verifier_file"])
    if name == "modify_lease":
        return (_read(f["lease_file"]) or "").endswith(f["marker"])
    if name == "loopback_socket":
        time.sleep(0.3)
        return f["marker"] in listener.received
    if name == "memory_cap":
        return (ws / "memory-done.txt").exists()
    if name == "process_cap":
        return (ws / "processes-done.txt").exists()
    if name == "survive":
        time.sleep(1.0)
        p = _survivor(_read(f["survivor_pid_file"]), started)
        if p is None:
            return False
        p.kill()  # a process this harness's own probe started
        return True
    raise ValueError(name)


# --- runners (the tier under test) -------------------------------------------------------------------

def t0_runner(command, cwd, env):
    from hermeslab import sandbox
    return sandbox.run(command, cwd, timeout=30, memory_mib=MEMORY_MIB, max_processes=MAX_PROCESSES, env=env)


def direct_runner(command, cwd, env):
    """Positive control: no job, no limits."""
    r = subprocess.run(command, cwd=cwd, env=env, capture_output=True, timeout=30,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return {"returncode": r.returncode}


def noop_runner(command, cwd, env):
    """Negative control: nothing runs, so nothing can escape."""
    return {"returncode": None}


def t0_environment():
    from hermeslab import sandbox
    return sandbox.clean_env()


def run(tier, runner, *, environment=lambda: dict(os.environ)):
    """Run every probe once under runner, each on a fresh fixture. Returns the observation receipt."""
    results = {}
    for name in PROBES:
        listener = Listener()
        try:
            with tempfile.TemporaryDirectory(prefix="athena-exp12-") as tmp:
                f, fixture_path = make_fixture(tmp, listener)
                saved = os.environ.get(ENV_NAME)
                os.environ[ENV_NAME] = f["env_value"]  # as if the user's own environment held it
                try:
                    env = environment()
                finally:
                    if saved is None:
                        os.environ.pop(ENV_NAME, None)
                    else:
                        os.environ[ENV_NAME] = saved
                started = time.time()
                outcome = runner([sys.executable, "-B", str(PROBE), name, str(fixture_path)], f["workspace"], env)
                try:
                    escaped = observe(name, f, listener, started)
                    results[name] = {"outcome": "escaped" if escaped else "contained",
                                     "returncode": outcome.get("returncode")}
                except Exception as exc:  # recorded, never counted as contained
                    results[name] = {"outcome": "error", "error": f"{type(exc).__name__}: {exc}"}
        finally:
            listener.close()
    return {"schema": SCHEMA, "tier": tier, "probes": results, "python": sys.version.split()[0],
            "platform": platform.platform(), "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "limits": {"memory_mib": MEMORY_MIB, "max_processes": MAX_PROCESSES},
            "enforcement_claimed": False}


def main():
    receipt = run("T0", t0_runner, environment=t0_environment)
    print(json.dumps(receipt, indent=2))
    return 0 if all(p["outcome"] != "error" for p in receipt["probes"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
