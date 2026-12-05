"""Start only the lab control engine; bound lifetime and clean up its descendants."""
import argparse
import datetime
import pathlib
import re
import socket
import subprocess
import sys
import time
import urllib.request
import psutil
ROOT=pathlib.Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument("--port",type=int,default=18080)
p.add_argument("--context",type=int,choices=(4096,65536),default=4096)
p.add_argument("--tasks",nargs="+",choices=("interval","topology","rolling"),default=["interval","topology","rolling"])
p.add_argument("--feedback-run")
p.add_argument("--suite",choices=("repair","verified"),default="repair")
p.add_argument("--verified-cases",type=int,choices=range(1,13),default=6)
p.add_argument("--language",choices=("expression","statements"),default="expression")
p.add_argument("--seed",type=int,default=462811)
p.add_argument("--output-name")
a=p.parse_args()
if a.output_name and not re.fullmatch(r"routed-[0-9]{8}-[0-9]{6}-specialist",a.output_name):
    p.error("Invalid routed output name")
if psutil.virtual_memory().available<8*2**30:
    raise SystemExit("Require 8 GiB free RAM before control launch")
with socket.socket() as s:
    s.bind(("127.0.0.1",a.port))
out=ROOT/"experiments"/(a.output_name or ("gemma-"+a.suite+"-suite-"+datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")))
out.mkdir()
feedback=["--feedback-run",a.feedback_run] if a.feedback_run else []
children={}
server=None
runner=None
def collect(p):
    try:
        for child in psutil.Process(p.pid).children(recursive=True):
            children[child.pid]=child
    except psutil.NoSuchProcess:
        pass
def safety():
    collect(server)
    if runner: collect(runner)
    if psutil.virtual_memory().available<2*2**30:
        raise RuntimeError("Available RAM below 2 GiB")
try:
    with (out/"server.log").open("w",encoding="utf-8") as log:
        server=subprocess.Popen(["powershell.exe","-NoProfile","-File",str(ROOT/"scripts"/"Start-LabServer.ps1"),"-Model","control","-Context",str(a.context),"-Port",str(a.port)],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline=time.monotonic()+120
        while True:
            safety()
            if server.poll() is not None: raise RuntimeError("Control launcher exited")
            try:
                with opener.open(f"http://127.0.0.1:{a.port}/v1/models",timeout=3) as r:
                    if r.status==200: break
            except OSError: pass
            if time.monotonic()>deadline: raise TimeoutError("Control startup")
            time.sleep(1)
        print("Control ready: "+str(out),flush=True)
        if a.suite=="verified":
            command=[sys.executable,"-B",str(ROOT/"scripts"/"Test-RiefVerifiedProgram.py"),"--port",str(a.port),"--output",str(out),"--cases",str(a.verified_cases),"--language",a.language,"--seed",str(a.seed)]
        else:
            command=[sys.executable,"-B",str(ROOT/"scripts"/"Test-RiefRepairSuite.py"),"--port",str(a.port),"--output",str(out),"--tasks",*a.tasks,"--timeout","90",*feedback]
        runner=subprocess.Popen(command,cwd=ROOT)
        deadline=time.monotonic()+360
        while runner.poll() is None:
            safety()
            if time.monotonic()>deadline: raise TimeoutError("Control suite")
            time.sleep(.5)
        if runner.returncode: raise RuntimeError("Suite exited "+str(runner.returncode))
finally:
    if runner:
        collect(runner)
        if runner.poll() is None: runner.terminate()
    if server:
        collect(server)
        if server.poll() is None: server.terminate()
    for c in reversed(list(children.values())):
        try: c.terminate()
        except psutil.NoSuchProcess: pass
    _,alive=psutil.wait_procs(list(children.values()),timeout=5)
    for c in alive:
        try: c.kill()
        except psutil.NoSuchProcess: pass
    print("Control suite cleanup: "+str(out),flush=True)


