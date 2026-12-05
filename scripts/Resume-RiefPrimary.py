"""Resume one genuine specialist failure with the primary model; revalidate prior evidence."""
import argparse
import hashlib
import importlib.util
import json
import pathlib
import random
import time
from repair_routing import Job,Stage,submitted,reviewed,save
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("verified",ROOT/"scripts"/"Test-RiefVerifiedProgram.py")
verified=importlib.util.module_from_spec(spec)
spec.loader.exec_module(verified)

def replay(prior):
    report=json.loads((prior/"verified-suite.json").read_text(encoding="utf-8"))
    if report["cases"]!=1 or len(report["results"])!=1:
        raise ValueError("Switch trial expects exactly one specialist case")
    if "gemma" not in report["model"].lower():
        raise ValueError("Unexpected specialist model")
    row=report["results"][0]
    seed=report["seed"]
    lang=report["language"]
    prompt,oracle=verified.task_for(random.Random(seed),0,lang)
    if row["task"]!="compose-1" or row["prompt"]!=prompt:
        raise ValueError("Prior task does not match regenerated contract")
    rng=random.Random(seed+10000)
    first=list(range(-40,41))+rng.sample(range(-500,-50),60)+rng.sample(range(51,501),60)+rng.sample(range(-900,-500),100)+rng.sample(range(501,901),100)
    second=first+rng.sample(range(-1500,-901),80)+rng.sample(range(901,1501),80)
    job=Job(row["task"])
    for i,attempt in enumerate(row["attempts"]):
        if i>1 or "error" in attempt:
            raise ValueError("Invalid specialist attempt")
        answer=attempt["answer"]
        raw=answer.encode("utf-8")
        job=submitted(job,hashlib.sha256(raw).hexdigest(),attempt["seconds"])
        score=verified.check(answer,oracle,first if i==0 else second,job.task,job.candidate_sha256,lang)
        if score!=attempt["score"]:
            raise ValueError("Stored score does not match independent replay")
        job=reviewed(job,raw,score)
    if row["stage"]!=job.stage.value:
        raise ValueError("Stored routing state mismatch")
    fresh=second+rng.sample(range(-2200,-1500),80)+rng.sample(range(1501,2201),80)
    return job,row,prompt,oracle,lang,fresh

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=18080)
    p.add_argument("--prior",required=True)
    p.add_argument("--output",type=pathlib.Path,required=True)
    a=p.parse_args()
    prior=(ROOT/"experiments"/a.prior).resolve()
    out=a.output.resolve()
    if prior.parent!=(ROOT/"experiments").resolve() or out.parent!=(ROOT/"experiments").resolve() or not out.is_dir():
        raise SystemExit("Invalid experiment path")
    job,row,prompt,oracle,language,inputs=replay(prior)
    if job.stage!=Stage.PRIMARY:
        raise SystemExit("No primary escalation required")
    base=f"http://127.0.0.1:{a.port}/v1"
    model=verified.restricted.request(base+"/models")["data"][0]["id"]
    if "qwen" not in model.lower() or "iq3_xxs" not in model.lower():
        raise SystemExit("Unexpected primary model")
    previous=row["attempts"][-1]
    query=prompt+"\nPrevious specialist attempt:\n"+previous["answer"]+"\nVerified failure:\n"+json.dumps(job.last_score["failure_examples"][0])+"\nReturn a corrected function satisfying the original contract exactly."
    (out/"primary-prompt.txt").write_text(query,encoding="utf-8")
    save(job,out/"job-state.json")
    t=time.monotonic()
    result={"prior":prior.name,"model":model,"task":job.task,"language":language,"specialist_seconds":job.request_seconds,"stage":"primary"}
    try:
        response=verified.restricted.request(base+"/chat/completions",{"model":model,"messages":[{"role":"user","content":query}],"temperature":0,"max_tokens":512,"stream":False,"chat_template_kwargs":{"enable_thinking":False}},timeout=240)
        elapsed=time.monotonic()-t
        (out/"primary-response.json").write_text(json.dumps(response,indent=2),encoding="utf-8")
        answer=response["choices"][0]["message"]["content"] or ""
        raw=answer.encode("utf-8")
        job=submitted(job,hashlib.sha256(raw).hexdigest(),elapsed)
        score=verified.check(answer,oracle,inputs,job.task,job.candidate_sha256,language)
        job=reviewed(job,raw,score)
        save(job,out/"job-state.json")
        result.update(stage=job.stage.value,primary_seconds=elapsed,combined_request_seconds=job.request_seconds,score=score,answer=answer,usage=response.get("usage"),timings=response.get("timings"))
    except Exception as exc:
        result.update(error=str(exc),primary_seconds=time.monotonic()-t)
    (out/"primary-result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result,indent=2),flush=True)
    return 1 if "error" in result else 0

if __name__=="__main__":
    raise SystemExit(main())
