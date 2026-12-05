"""Safe automated synthesis benchmark using a non-executing arithmetic AST interpreter."""
import argparse
import datetime
import hashlib
import importlib.util
import json
import pathlib
import random
import time
from repair_routing import Job,Stage,submitted,reviewed,save
import restricted_statements

ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("restricted",ROOT/"scripts"/"Test-RiefCode.py")
restricted=importlib.util.module_from_spec(spec)
spec.loader.exec_module(restricted)

def task_for(rng,i,language):
    a,b,c,d,k,m=[rng.randrange(2,10) for _ in range(6)]
    cutoff=rng.randrange(-12,13)
    if i%3==0:
        text=f"First let y be {a}*x+{b} if x is less than {cutoff}, else x*x-{c}. If y is divisible by {k}, return y//{k}; otherwise return y modulo {m} minus {d}."
        def oracle(x):
            y=a*x+b if x<cutoff else x*x-c
            if y%k==0: return y//k
            return y%m-d
    elif i%3==1:
        text=f"If x is negative, let y=-x; otherwise let y=x. If y modulo {k} equals {b%k}, return {a}*y-{c}; otherwise if y is greater than {d}, return y*y+{m}; otherwise return y modulo {c}."
        def oracle(x):
            y=abs(x)
            if y%k==b%k: return a*y-c
            if y>d: return y*y+m
            return y%c
    else:
        text=f"Let y=x modulo {k}. If y is at most {k//2}, let z={a}*x-{b}; otherwise let z=x//{c}+{d}. If z is negative return -z; otherwise return z modulo {m}."
        def oracle(x):
            y=x%k
            z=a*x-b if y<=k//2 else x//c+d
            return abs(z) if z<0 else z%m
    prompt=("Write exactly one Python function transform(x) with a single return expression. "
        "Only integer constants, x, +,-,*,//,%, comparisons and conditional expressions are allowed. "
        "No assignments, imports, function calls, boolean operators, additional names, annotations or explanations. "
        "Substitute any intermediate expressions for y/z. Python floor division and modulo semantics apply. "
        +text)
    if language=="statements":
        prompt=("Write only valid Python source defining transform(x). Local integer assignments, if/else, return, abs(x), arithmetic +,-,*,//,%, comparisons and conditional expressions are allowed. No loops, imports, other function calls or explanations. Use ordinary if statements rather than and/or arithmetic shortcuts. Preserve Python floor division and modulo semantics. "+text)
    return prompt,oracle

def check(answer,oracle,inputs,task,digest,language):
    failures=[]
    try:
        expr=restricted_statements.parse(answer) if language=="statements" else restricted.parse_function(answer)
    except Exception as exc:
        return {"task":task,"sha256":digest,"checks":len(inputs),"passed":0,"failed":len(inputs),"pass":False,"failure_examples":[{"error":str(exc)}]}
    for x in inputs:
        expected=oracle(x)
        try:
            actual=restricted_statements.run(expr,x) if language=="statements" else restricted.interpret(expr,x)
        except Exception as exc:
            actual=type(exc).__name__
        if type(actual) is not int or actual!=expected:
            failures.append({"x":x,"expected":expected,"actual":actual})
    return {"task":task,"sha256":digest,"checks":len(inputs),"passed":len(inputs)-len(failures),"failed":len(failures),"pass":not failures,"failure_examples":failures[:3]}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=18080)
    p.add_argument("--output",type=pathlib.Path,required=True)
    p.add_argument("--seed",type=int,default=462811)
    p.add_argument("--cases",type=int,choices=range(1,13),default=6)
    p.add_argument("--language",choices=("expression","statements"),default="expression")
    args=p.parse_args()
    out=args.output.resolve()
    if out.parent!=(ROOT/"experiments").resolve() or not out.is_dir(): raise SystemExit("Invalid output")
    base=f"http://127.0.0.1:{args.port}/v1"
    model=restricted.request(base+"/models")["data"][0]["id"]
    rng=random.Random(args.seed)
    rows=[]
    start=time.monotonic()
    for i in range(args.cases):
        task=f"compose-{i+1}"
        prompt,oracle=task_for(rng,i,args.language)
        # Public feedback exposes just one failure; second attempt sees disjoint randomized inputs.
        check_rng=random.Random(args.seed+10000+i)
        sets=[list(range(-40,41))+check_rng.sample(range(-500,-50),60)+check_rng.sample(range(51,501),60),
              check_rng.sample(range(-900,-500),100)+check_rng.sample(range(501,901),100)]
        job=Job(task)
        attempts=[]
        active_prompt=prompt
        for j in range(2):
            t=time.monotonic()
            try:
                resp=restricted.request(base+"/chat/completions",{"model":model,"messages":[{"role":"user","content":active_prompt}],"temperature":0,"max_tokens":1024,"stream":False,"chat_template_kwargs":{"enable_thinking":False}},timeout=90)
                answer=resp["choices"][0]["message"]["content"] or ""
                elapsed=time.monotonic()-t
                raw=answer.encode("utf-8")
                job=submitted(job,hashlib.sha256(raw).hexdigest(),elapsed)
                inputs=sets[0]+sets[1] if j==0 else sets[0]+sets[1]+check_rng.sample(range(-1500,-901),80)+check_rng.sample(range(901,1501),80)
                score=check(answer,oracle,inputs,task,job.candidate_sha256,args.language)
                job=reviewed(job,raw,score)
                attempts.append({"answer":answer,"seconds":elapsed,"score":score,"usage":resp.get("usage"),"timings":resp.get("timings")})
            except Exception as exc:
                attempts.append({"error":str(exc),"seconds":time.monotonic()-t})
                break
            if job.stage!=Stage.RETRY: break
            active_prompt=prompt+"\nPrevious attempt:\n"+answer+"\nVerified counterexample:\n"+json.dumps(score["failure_examples"][0])+"\nRepair and return only the function."
        save(job,out/(task+"-state.json"))
        row={"task":task,"prompt":prompt,"stage":job.stage.value,"request_seconds":sum(a["seconds"] for a in attempts),"attempts":attempts}
        rows.append(row)
        report={"schema":1,"model":model,"seed":args.seed,"language":args.language,"domain":"restricted integer program synthesis, no generated Python execution","cases":len(rows),"accepted":sum(r["stage"]=="accepted_benchmark" for r in rows),"first_attempt_passes":sum(bool(r["attempts"] and r["attempts"][0].get("score",{}).get("pass")) for r in rows),"request_seconds":sum(r["request_seconds"] for r in rows),"wall_seconds":time.monotonic()-start,"results":rows}
        (out/"verified-suite.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        print(json.dumps({"task":task,"stage":job.stage.value,"attempts":len(attempts),"seconds":job.request_seconds,"last_score":job.last_score}),flush=True)
    return 0

if __name__=="__main__":
    raise SystemExit(main())


