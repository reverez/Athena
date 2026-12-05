"""One primary inference session for independently replayed specialist failures."""
import argparse
import hashlib
import importlib.util
import json
import pathlib
import random
import time
from repair_routing import Job,Stage,submitted,reviewed,save
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("planner",ROOT/"scripts"/"Plan-RiefRoutingBatch.py")
planner=importlib.util.module_from_spec(spec)
spec.loader.exec_module(planner)
verified=planner.verified

def prepare(prior,limit):
    plan=planner.plan(prior,"expression")
    report=json.loads((prior/"verified-suite.json").read_text(encoding="utf-8"))
    selected={item["task"] for item in plan["pending_primary"][:limit]}
    rng=random.Random(report["seed"])
    prepared=[]
    for i,row in enumerate(report["results"]):
        prompt,oracle=verified.task_for(rng,i,plan["language"])
        if row["task"] not in selected: continue
        check_rng=random.Random(report["seed"]+10000+i)
        first=list(range(-40,41))+check_rng.sample(range(-500,-50),60)+check_rng.sample(range(51,501),60)+check_rng.sample(range(-900,-500),100)+check_rng.sample(range(501,901),100)
        second=first+check_rng.sample(range(-1500,-901),80)+check_rng.sample(range(901,1501),80)
        job=Job(row["task"])
        for j,a in enumerate(row["attempts"]):
            raw=a["answer"].encode("utf-8")
            job=submitted(job,hashlib.sha256(raw).hexdigest(),a["seconds"])
            score=verified.check(a["answer"],oracle,first if j==0 else second,job.task,job.candidate_sha256,plan["language"])
            if score!=a["score"]: raise ValueError("Evidence changed")
            job=reviewed(job,raw,score)
        if job.stage!=Stage.PRIMARY or prompt!=row["prompt"]: raise ValueError("Invalid escalation")
        inputs=second+check_rng.sample(range(-2200,-1500),80)+check_rng.sample(range(1501,2201),80)
        query=prompt+"\nPrevious specialist attempt:\n"+row["attempts"][-1]["answer"]+"\nVerified failure:\n"+json.dumps(job.last_score["failure_examples"][0])+"\nReturn a corrected function satisfying the original contract exactly."
        prepared.append((job,query,oracle,inputs,plan["language"]))
    return plan,prepared

def atomic(path,data):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(data,indent=2,allow_nan=False),encoding="utf-8")
    temp.replace(path)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=18080)
    p.add_argument("--prior",required=True)
    p.add_argument("--output",type=pathlib.Path,required=True)
    p.add_argument("--limit",type=int,choices=(1,2,3),default=2)
    a=p.parse_args()
    prior=(ROOT/"experiments"/a.prior).resolve()
    out=a.output.resolve()
    if prior.parent!=(ROOT/"experiments").resolve() or out.parent!=(ROOT/"experiments").resolve() or not out.is_dir():
        raise SystemExit("Invalid experiment path")
    plan,prepared=prepare(prior,a.limit)
    if not prepared: raise SystemExit("No verified escalation required")
    base=f"http://127.0.0.1:{a.port}/v1"
    model=verified.restricted.request(base+"/models")["data"][0]["id"]
    if "qwen" not in model.lower() or "iq3_xxs" not in model.lower(): raise SystemExit("Unexpected primary model")
    start=time.monotonic()
    rows=[]
    report={"schema":1,"prior":prior.name,"model":model,"selected":[item[0].task for item in prepared],"deferred":[x["task"] for x in plan["pending_primary"][len(prepared):]],"results":rows,"status":"running","primary_sessions":1}
    def receipt():
        report.update(wall_seconds=time.monotonic()-start,accepted=sum(x["stage"]=="accepted_benchmark" for x in rows),primary_request_seconds=sum(x["primary_seconds"] for x in rows),combined_request_seconds=sum(x["primary_seconds"]+x["specialist_seconds"] for x in rows))
        atomic(out/"primary-batch-result.json",report)
    receipt()
    for job,query,oracle,inputs,language in prepared:
        sub=out/job.task
        sub.mkdir()
        save(job,sub/"job-state.json")
        (sub/"prompt.txt").write_text(query,encoding="utf-8")
        t=time.monotonic()
        row={"task":job.task,"specialist_seconds":job.request_seconds,"stage":"primary"}
        try:
            response=verified.restricted.request(base+"/chat/completions",{"model":model,"messages":[{"role":"user","content":query}],"temperature":0,"max_tokens":512,"stream":False,"chat_template_kwargs":{"enable_thinking":False}},timeout=180)
            elapsed=time.monotonic()-t
            atomic(sub/"response.json",response)
            answer=response["choices"][0]["message"]["content"] or ""
            raw=answer.encode("utf-8")
            job=submitted(job,hashlib.sha256(raw).hexdigest(),elapsed)
            score=verified.check(answer,oracle,inputs,job.task,job.candidate_sha256,language)
            job=reviewed(job,raw,score)
            save(job,sub/"job-state.json")
            row.update(stage=job.stage.value,primary_seconds=elapsed,score=score,answer=answer,usage=response.get("usage"),timings=response.get("timings"))
        except Exception as exc:
            row.update(stage="runtime_error",error=str(exc),primary_seconds=time.monotonic()-t)
        rows.append(row)
        receipt()
        print(json.dumps({"task":row["task"],"stage":row["stage"],"seconds":row["primary_seconds"],"score":row.get("score"),"error":row.get("error")}),flush=True)
        if row["stage"]=="runtime_error":
            report["status"]="interrupted"
            break
    if report["status"]=="running": report["status"]="complete"
    receipt()
    return int(report["status"]!="complete")

if __name__=="__main__":
    raise SystemExit(main())

