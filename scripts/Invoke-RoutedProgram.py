"""Sequential local model switching, one specialist case and at most one primary request."""
import argparse
import datetime
import json
import pathlib
import socket
import subprocess
import sys
import time
import importlib.util

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hermeslab import lease  # noqa: E402
from hermeslab.engine import engines_running  # noqa: E402
spec=importlib.util.spec_from_file_location("resume",ROOT/"scripts"/"Resume-RiefPrimary.py")
resume=importlib.util.module_from_spec(spec)
spec.loader.exec_module(resume)
p=argparse.ArgumentParser()
p.add_argument("--port",type=int,default=18080)
p.add_argument("--seed",type=int,default=462811)
p.add_argument("--language",choices=("expression","statements"),default="expression")
p.add_argument("--primary-ram-budget-gib",type=int,choices=range(0,11),default=8,
               help="hot-expert RAM budget for the Qwen stage (0 = the older plain mmap arm, 12 GiB cap)")
a=p.parse_args()
stamp=datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
name="routed-"+stamp
out=ROOT/"experiments"/name
out.mkdir()
specialist=name+"-specialist"
primary=name+"-primary"
record={"schema":1,"language":a.language,"seed":a.seed,"specialist":specialist,"primary":primary,"status":"starting","stages":[]}
start=time.monotonic()

def receipt():
    record["wall_seconds"]=time.monotonic()-start
    temp=out/"routing-summary.tmp"
    temp.write_text(json.dumps(record,indent=2),encoding="utf-8")
    temp.replace(out/"routing-summary.json")

def idle():
    authority = lease.inspect()
    if authority["holder"] or authority["stale"] or authority["barrier"] or engines_running():
        raise RuntimeError("Inference is active or needs recovery; inspect with scripts/Clear-InferenceRecovery.py")
    with socket.socket() as s:
        s.bind(("127.0.0.1",a.port))

def stage(command,label):
    idle()
    t=time.monotonic()
    record["status"]=label
    receipt()
    # Each wrapper has its own startup, request, memory and cleanup bounds.
    with (out/(label+".log")).open("w",encoding="utf-8") as log:
        proc=subprocess.run([sys.executable,"-B",*command],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
    entry={"stage":label,"wall_seconds":time.monotonic()-t,"returncode":proc.returncode}
    record["stages"].append(entry)
    receipt()
    if proc.returncode: raise RuntimeError(label+" failed; see stage log")
    idle()
    print(json.dumps(entry),flush=True)

try:
    stage([str(ROOT/"scripts"/"Invoke-ControlRepairSuite.py"),"--port",str(a.port),"--suite","verified","--verified-cases","1","--language",a.language,"--seed",str(a.seed),"--output-name",specialist],"specialist")
    job,row,*_=resume.replay(ROOT/"experiments"/specialist)
    record["specialist_outcome"]=job.stage.value
    record["specialist_request_seconds"]=job.request_seconds
    receipt()
    if job.stage==resume.Stage.PRIMARY:
        memory=(["--working-set-gib",str(a.primary_ram_budget_gib+8),"--ram-budget-gib",str(a.primary_ram_budget_gib)]
                if a.primary_ram_budget_gib else ["--working-set-gib","12"])
        record["primary_memory_args"]=memory
        stage([str(ROOT/"scripts"/"Invoke-StrataThroughput.py"),"dflash2","--context","4096",*memory,"--port",str(a.port),"--suite","primary","--prior",specialist,"--output-name",primary],"primary")
        result=json.loads((ROOT/"experiments"/primary/"primary-result.json").read_text(encoding="utf-8"))
        record.update(primary_result=result,status=result["stage"])
    else:
        record["status"]=job.stage.value
except Exception as exc:
    record.update(status="error",error=str(exc))
finally:
    receipt()
    print(json.dumps(record,indent=2),flush=True)
raise SystemExit(1 if record["status"]=="error" else 0)
