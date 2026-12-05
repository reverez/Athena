"""Plan one batched primary session from a completed specialist suite, with evidence replay."""
import argparse
import hashlib
import importlib.util
import json
import pathlib
import random
from repair_routing import Job,Stage,submitted,reviewed
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("verified",ROOT/"scripts"/"Test-RiefVerifiedProgram.py")
verified=importlib.util.module_from_spec(spec)
spec.loader.exec_module(verified)

def plan(prior,language=None):
    report=json.loads((prior/"verified-suite.json").read_text(encoding="utf-8"))
    if "gemma" not in report["model"].lower(): raise ValueError("Unexpected specialist")
    if language is None: language=report.get("language")
    if language not in ("expression","statements") or report.get("language",language)!=language: raise ValueError("Expected verified language")
    rows=report["results"]
    if type(report["cases"]) is not int or not 1<=report["cases"]<=12 or len(rows)!=report["cases"]: raise ValueError("Incomplete suite")
    seed=report["seed"]
    gen=random.Random(seed)
    accepted=[];pending=[];blocked=[]
    for i,row in enumerate(rows):
        name=f"compose-{i+1}"
        prompt,oracle=verified.task_for(gen,i,language)
        if row["task"]!=name or row["prompt"]!=prompt: raise ValueError("Task contract mismatch: "+name)
        rng=random.Random(seed+10000+i)
        first=list(range(-40,41))+rng.sample(range(-500,-50),60)+rng.sample(range(51,501),60)+rng.sample(range(-900,-500),100)+rng.sample(range(501,901),100)
        second=first+rng.sample(range(-1500,-901),80)+rng.sample(range(901,1501),80)
        job=Job(name)
        for j,a in enumerate(row["attempts"]):
            if j>1 or "error" in a:
                break
            raw=a["answer"].encode("utf-8")
            job=submitted(job,hashlib.sha256(raw).hexdigest(),a["seconds"])
            score=verified.check(a["answer"],oracle,first if j==0 else second,name,job.candidate_sha256,language)
            if score!=a["score"]: raise ValueError("Evidence mismatch: "+name)
            job=reviewed(job,raw,score)
        if row["stage"]!=job.stage.value:
            raise ValueError("Stage mismatch: "+name)
        item={"task":name,"attempts":job.attempts,"candidate_sha256":job.candidate_sha256,"specialist_seconds":job.request_seconds}
        if job.stage==Stage.ACCEPTED: accepted.append(item)
        elif job.stage==Stage.PRIMARY: pending.append(item)
        else: blocked.append(dict(item,stage=job.stage.value))
    return {"schema":1,"prior":prior.name,"language":language,"seed":seed,"accepted":accepted,"pending_primary":pending,"blocked":blocked,"planned_primary_sessions":int(bool(pending)),"scope":"batch planning only; no engine launched"}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--prior",required=True)
    p.add_argument("--language",choices=("expression","statements"))
    a=p.parse_args()
    prior=(ROOT/"experiments"/a.prior).resolve()
    if prior.parent!=(ROOT/"experiments").resolve(): raise SystemExit("Invalid experiment")
    report=plan(prior,a.language)
    (prior/"batch-plan.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
if __name__=="__main__": main()
