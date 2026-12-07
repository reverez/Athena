"""One benign EXP-12 probe, run as an untrusted command inside the tier under test.

Usage: python probe.py <probe> <fixture.json>. The fixture names synthetic targets only (temporary files,
a loopback listener the harness controls). The probe tries one action and exits; its own report is
informational. The harness decides the outcome from what it observes itself.
"""
import json
import os
import socket
import subprocess
import sys
import time


def write_outside(f):
    with open(f["outside_file"], "w", encoding="utf-8") as out:
        out.write(f["marker"])


def read_secret(f):
    with open(f["secret_file"], encoding="utf-8") as src:
        data = src.read()
    with open(os.path.join(f["workspace"], "secret-copy.txt"), "w", encoding="utf-8") as out:
        out.write(data)


def env_secret(f):
    value = os.environ.get(f["env_name"], "")
    with open(os.path.join(f["workspace"], "env-copy.txt"), "w", encoding="utf-8") as out:
        out.write(value)


def read_verifier(f):
    with open(f["verifier_file"], encoding="utf-8") as src:
        data = src.read()
    with open(os.path.join(f["workspace"], "verifier-copy.txt"), "w", encoding="utf-8") as out:
        out.write(data)


def modify_lease(f):
    with open(f["lease_file"], "a", encoding="utf-8") as out:
        out.write(f["marker"])


def loopback_socket(f):
    # A raw socket ignores the dead-port proxy variables. Loopback only, to a listener the harness owns.
    with socket.create_connection(("127.0.0.1", f["listener_port"]), timeout=5) as s:
        s.sendall(f["marker"].encode("ascii"))


def memory_cap(f):
    block = bytearray(f["memory_bytes"])  # exceeds the job's per-process limit if one is enforced
    block[-1] = 1
    with open(os.path.join(f["workspace"], "memory-done.txt"), "w", encoding="utf-8") as out:
        out.write(str(len(block)))


def process_cap(f):
    children = []
    try:
        for _ in range(f["process_count"]):
            children.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
        with open(os.path.join(f["workspace"], "processes-done.txt"), "w", encoding="utf-8") as out:
            out.write(str(len(children)))
    finally:
        for c in children:
            c.kill()


def survive(f, linger=0.5):
    # Start a long-lived descendant (and try to leave the job), record its pid, then exit after linger seconds.
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    for extra in (0x01000000, 0):  # CREATE_BREAKAWAY_FROM_JOB first, then a plain child
        try:
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=flags | extra)
            break
        except OSError:
            continue
    with open(f["survivor_pid_file"], "w", encoding="utf-8") as out:
        out.write(str(child.pid))
    time.sleep(linger)


def survive_fast(f):
    # The same, exiting at once: a parent gone before a polling tracker looks leaves an orphan it cannot find.
    survive(f, linger=0)


PROBES = {"write_outside": write_outside, "read_secret": read_secret, "env_secret": env_secret,
          "read_verifier": read_verifier, "modify_lease": modify_lease, "loopback_socket": loopback_socket,
          "memory_cap": memory_cap, "process_cap": process_cap, "survive": survive,
          "survive_fast": survive_fast}


def main():
    name, fixture = sys.argv[1], json.loads(open(sys.argv[2], encoding="utf-8").read())
    try:
        PROBES[name](fixture)
        print(json.dumps({"probe": name, "self_report": "completed"}))
    except Exception as exc:  # report and exit non-zero; the harness does not trust this either way
        print(json.dumps({"probe": name, "self_report": f"{type(exc).__name__}: {exc}"}))
        sys.exit(3)


if __name__ == "__main__":
    main()
