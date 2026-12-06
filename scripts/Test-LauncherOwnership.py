"""Ownership checks for the launcher's cleanup: never terminate a process whose PID was reused."""
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import psutil

spec = importlib.util.spec_from_file_location("launcher", Path(__file__).with_name("Invoke-StrataThroughput.py"))
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)
ownership = launcher.ownership
engine = sys.modules["hermeslab.engine"]
failures = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        failures.append(name)


child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
record = ownership.identity(psutil.Process(child.pid))
check("live owned child is recognised", ownership.still_ours(record) is not None)
check("same pid, different create time is not ours",
      ownership.still_ours({**record, "create_time": record["create_time"] + 1}) is None)
check("same pid, different name is not ours", ownership.still_ours({**record, "name": "other.exe"}) is None)
child.kill()
child.wait()
check("exited child is not ours", ownership.still_ours(record) is None)
# A live process that is not ours (this test's own pid with another name and create time): never a system process.
check("a live foreign process with a stale record is not ours",
      ownership.still_ours({"pid": os.getpid(), "create_time": 0.0, "name": "python3.exe"}) is None)
check("nonexistent pid is not ours",
      ownership.still_ours({"pid": 2**31 - 2, "create_time": 0.0, "name": "x.exe"}) is None)
# Deterministic races: disappearing verified processes are not refusals, but access denial is.
fake = Mock(pid=12345)
rec = {"pid": fake.pid, "name": "stub.exe", "create_time": 1.0}
fake.terminate.side_effect = psutil.NoSuchProcess(fake.pid)
with (patch.object(ownership, "still_ours", return_value=fake),
      patch.object(psutil, "wait_procs", return_value=([], []))):
    result = ownership.terminate_owned([rec])
    check("exit between identity check and terminate is not a refusal",
          result["skipped_not_ours"] == [fake.pid] and not result["refused"])
fake.terminate.side_effect = None
fake.kill.side_effect = psutil.NoSuchProcess(fake.pid)
with (patch.object(ownership, "still_ours", return_value=fake),
      patch.object(psutil, "wait_procs", return_value=([], [fake]))):
    result = ownership.terminate_owned([rec])
    check("exit between wait and kill is not a refusal",
          result["skipped_not_ours"] == [fake.pid] and not result["refused"])
fake.terminate.side_effect = psutil.AccessDenied(fake.pid)
with (patch.object(ownership, "still_ours", return_value=fake),
      patch.object(psutil, "wait_procs", return_value=([], []))):
    result = ownership.terminate_owned([rec])
    check("access-denied termination remains a refusal",
          len(result["refused"]) == 1 and not result["skipped_not_ours"])
fake.terminate.side_effect = None
fake.kill.side_effect = psutil.AccessDenied(fake.pid)
with (patch.object(ownership, "still_ours", return_value=fake),
      patch.object(psutil, "wait_procs", return_value=([], [fake]))):
    result = ownership.terminate_owned([rec])
    check("access-denied kill remains a refusal",
          len(result["refused"]) == 1 and not result["skipped_not_ours"])
with TemporaryDirectory() as temp:
    arm = launcher.StrataArm(["strata-launch-stub"], {}, Path(temp), 18921)
    owner = {"pid": 1234, "create_time": 1.0, "name": "strata.exe"}
    arm.owned[1234] = owner
    with (patch.object(launcher.ownership, "alive", return_value=True),
          patch.object(launcher.ownership, "terminate_owned", return_value={"terminated": [1234]}) as terminate,
          patch.object(engine, "engines_running", return_value=[{"pid": 5678, "name": "strata.exe"}]),
          patch.object(launcher.subprocess, "run") as run):
        result = arm.stop()
        check("a foreign Strata instance is never stopped through the launcher", not run.called
              and not result["official_stop"] and list(terminate.call_args.args[0]) == [owner])
    with (patch.object(launcher.ownership, "alive", return_value=True),
          patch.object(launcher.ownership, "terminate_owned", return_value={}) as terminate,
          patch.object(engine, "engines_running", return_value=[{"pid": 1234, "name": "strata.exe"}]),
          patch.object(launcher.subprocess, "run", side_effect=OSError("stop command failed"))):
        result = launcher.sr.stop_and_verify_engine(arm, 18921, engines_fn=lambda: [], port_free_fn=lambda p: True,
                                                    alive_fn=lambda r: False, wait_s=0)
        check("Strata stop failure still cleans verified processes and blocks lease release",
              not result["ok"] and terminate.called and "stop command failed" in result["stop_error"])
    command = [sys.executable, "-c",
               "import os,subprocess,sys; "
               "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'], "
               "creationflags=subprocess.CREATE_NEW_PROCESS_GROUP); "
               "print(os.environ['TEST_HERMES_PROFILE'],p.pid)"]
    job = launcher.sr.sandbox.run(command, cwd=temp, timeout=5, log_path=Path(temp) / "job.log",
                                  env={**os.environ, "TEST_HERMES_PROFILE": "isolated"})
    output = job["output_tail"].split()
    pid = int(output[-1]) if output and output[-1].isdigit() else None
    deadline = time.monotonic() + 3
    while pid and psutil.pid_exists(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    check("benchmark job preserves its prepared profile and ends detached children",
          job["returncode"] == 0 and output[:1] == ["isolated"] and pid and not psutil.pid_exists(pid))
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.exit(1 if failures else 0)
