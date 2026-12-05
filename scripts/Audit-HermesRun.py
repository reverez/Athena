"""Read-only diagnostics of a Hermes experiment; no inference requests or profile writes."""
import argparse
import datetime
import json
import pathlib
import re
import sqlite3
ROOT=pathlib.Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument("run")
args=parser.parse_args()
run=(ROOT/"experiments"/args.run).resolve()
if run.parent!=(ROOT/"experiments").resolve() or not run.is_dir():
    raise SystemExit("Specify one existing experiment directory")
agent=run/"hermes-home"/"logs"/"agent.log"
raw=agent.read_text(encoding="utf-8",errors="replace")
calls=[]
for line in raw.splitlines():
    m=re.search(r"API call #(\d+): .*? in=(\d+) out=(\d+) total=(\d+) latency=([\d.]+)s",line)
    if not m: continue
    n,inp,out,total,sec=m.groups()
    cache=re.search(r"cache=(\d+)/(\d+)",line)
    calls.append({"call":int(n),"input":int(inp),"output":int(out),"seconds":float(sec),"cached_input":int(cache.group(1)) if cache else None})
tool_success=len(re.findall(r"tool terminal completed",raw,re.I))
tool_error=len(re.findall(r"Tool terminal returned error",raw,re.I))
stall_count=len(re.findall(r"API call failed .*?CPU expert pool stalled",raw,re.I))
blocked=len(re.findall(r"Tool terminal returned error .*?BLOCKED:",raw,re.I))
db=run/"hermes-home"/"state.db"
roles={}
tools={}
if db.is_file():
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=5) as con:
        for role,n in con.execute("SELECT role,count(*) FROM messages GROUP BY role"):
            roles[role]=n
        for (raw_calls,) in con.execute("SELECT tool_calls FROM messages WHERE tool_calls IS NOT NULL"):
            try:
                for call in json.loads(raw_calls) or []:
                    name=call.get("function",{}).get("name") or call.get("name") or "unknown"
                    tools[name]=tools.get(name,0)+1
            except (TypeError,ValueError):
                continue
report={"schema":1,"run":run.name,"timestamp":datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "final_result_present":(run/"result.json").exists(),"completed_model_requests":calls,
        "completed_request_seconds_sum":round(sum(c["seconds"] for c in calls),3),
        "output_tokens_sum":sum(c["output"] for c in calls),"api_stall_error_events":stall_count,
        "terminal_completed_events":tool_success,"terminal_error_events":tool_error,"blocked_command_events":blocked,
        "database_roles":roles,"tool_call_names":tools}
if calls and report["completed_request_seconds_sum"]:
    report["aggregate_output_tokens_per_request_second"]=round(report["output_tokens_sum"]/report["completed_request_seconds_sum"],3)
out=ROOT/"experiments"/(run.name+"-audit.json")
out.write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps(report,indent=2))
