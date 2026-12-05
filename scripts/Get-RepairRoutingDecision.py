"""Advisory, fail-closed routing for reviewed lab repair candidates."""
import argparse
import hashlib
import json
import pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument("--run",required=True)
p.add_argument("--task",choices=("interval","topology","rolling"),required=True)
p.add_argument("--attempt",type=int,choices=(1,2),required=True)
p.add_argument("--model-tier",choices=("specialist","primary"),default="specialist")
a=p.parse_args()
run=(ROOT/"experiments"/a.run).resolve()
if run.parent!=(ROOT/"experiments").resolve() or not run.is_dir():
    raise SystemExit("Invalid experiment directory")
task=run/a.task
candidate=task/"candidate.py.txt"
score=task/"independent-score.json"
def decide():
    if not candidate.is_file() or not score.is_file():
        return "REVIEW_REQUIRED","No reviewed candidate or score"
    try:
        s=json.loads(score.read_text(encoding="utf-8"))
        digest=hashlib.sha256(candidate.read_bytes()).hexdigest()
        if s["run"]!=a.run or s["task"]!=a.task or s["sha256"]!=digest:
            return "REVIEW_REQUIRED","Score does not match current candidate"
        checks=s["checks"];passed=s["passed"];failed=s["failed"]
        if type(checks) is not int or checks<=0 or type(passed) is not int or type(failed) is not int or not 0<=passed<=checks or passed+failed!=checks or s["pass"]!=(failed==0):
            return "REVIEW_REQUIRED","Invalid score counters"
    except (KeyError,TypeError,ValueError,OSError):
        return "REVIEW_REQUIRED","Invalid verification record"
    if failed==0:
        return "ACCEPT_BENCHMARK","All reviewed checks passed; not a general correctness guarantee"
    if a.model_tier=="specialist":
        return ("RETRY_WITH_COUNTEREXAMPLE","One bounded retry allowed") if a.attempt==1 else ("ESCALATE_TO_QWEN","Specialist retry exhausted")
    return "STOP_FOR_REVIEW","Primary model failed independent checks"
decision,reason=decide()
report={"run":a.run,"task":a.task,"attempt":a.attempt,"tier":a.model_tier,"decision":decision,"reason":reason,"scope":"advisory routing; no automatic code execution or model switch"}
(task/f"routing-attempt-{a.attempt}.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps(report,indent=2))
