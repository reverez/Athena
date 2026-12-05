"""Ownership checks for the launcher's cleanup: never terminate a process whose PID was reused."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import psutil

spec = importlib.util.spec_from_file_location("launcher", Path(__file__).with_name("Invoke-StrataThroughput.py"))
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)
failures = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        failures.append(name)


child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
record = launcher._identity(psutil.Process(child.pid))
check("live owned child is recognised", launcher._still_ours(record) is not None)
check("same pid, different create time is not ours", launcher._still_ours((record[0], record[1] + 1, record[2])) is None)
check("same pid, different name is not ours", launcher._still_ours((record[0], record[1], "other.exe")) is None)
child.kill()
child.wait()
check("exited child is not ours", launcher._still_ours(record) is None)
system = psutil.Process(4)
check("protected system process with a stale record is not ours",
      launcher._still_ours((4, 0.0, "python3.exe")) is None)
check("nonexistent pid is not ours", launcher._still_ours((2**31 - 2, 0.0, "x.exe")) is None)
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.exit(1 if failures else 0)
