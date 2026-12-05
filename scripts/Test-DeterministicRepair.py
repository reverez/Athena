"""Bounded, single-request code-repair workflow. Never execute model-generated code here."""
import argparse
import ast
import hashlib
import importlib.util
import json
import pathlib
import re
import subprocess
import sys
import time
import urllib.request

ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("fixture_source",ROOT/"scripts"/"Test-QwenHermesTask.py")
fixture=importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=18080)
    p.add_argument("--output",type=pathlib.Path,required=True)
    args=p.parse_args()
    out=args.output.resolve()
    if out.parent!=(ROOT/"experiments").resolve() or not out.is_dir():
        raise SystemExit("Output must be a lab experiment directory")
    work=out/"fixture"
    work.mkdir()
    (work/"coverage_minutes.py").write_text(fixture.MODULE,encoding="utf-8")
    (work/"test_coverage_minutes.py").write_text(fixture.PUBLIC,encoding="utf-8")
    start=time.monotonic()
    red=subprocess.run([sys.executable,"-B","-m","unittest","-v"],cwd=work,capture_output=True,text=True,timeout=20)
    (out/"public-before.log").write_text(red.stdout+red.stderr,encoding="utf-8")
    if red.returncode!=1:
        raise RuntimeError("Expected the original public test failure")
    prompt=("Repair the Python function below. Return only the complete replacement source for coverage_minutes.py. "
            "No explanations, no tools, no test modifications. covered_minutes accepts an iterable of integer "
            "(start,end) pairs and returns the length of their half-open union. Handle unsorted, overlapping, "
            "touching, empty and negative intervals; raise ValueError for end < start; do not mutate input. "
            "Standard library only.\n\nSOURCE:\n"+fixture.MODULE+
            "\nPUBLIC TESTS:\n"+fixture.PUBLIC+"\nFAILING TEST OUTPUT:\n"+(red.stdout+red.stderr)[-2500:])
    (out/"repair-prompt.txt").write_text(prompt,encoding="utf-8")
    endpoint=f"http://127.0.0.1:{args.port}/v1"
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def request(path,body=None,timeout=180):
        data=None if body is None else json.dumps(body).encode()
        req=urllib.request.Request(endpoint+path,data=data,headers={"Content-Type":"application/json"})
        with client.open(req,timeout=timeout) as response:
            return json.load(response)
    model=request("/models",timeout=10)["data"][0]["id"]
    record={"schema":1,"model":model,"workflow":"deterministic-context-single-request","model_requests":1,"public_before_exit":red.returncode}
    t=time.monotonic()
    try:
        result=request("/chat/completions",{"model":model,"messages":[{"role":"user","content":prompt}],"temperature":0,"max_tokens":768,"stream":False,"chat_template_kwargs":{"enable_thinking":False}},timeout=180)
        record["request_seconds"]=time.monotonic()-t
        (out/"repair-response.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
        msg=result["choices"][0]["message"]
        answer=(msg.get("content") or "").strip()
        fence=chr(96)*3
        if answer.startswith(fence) and answer.endswith(fence):
            answer=answer[3:-3].strip()
            if answer.startswith("python"):
                answer=answer[6:].lstrip()
        ast.parse(answer)
        (out/"candidate.py.txt").write_text(answer,encoding="utf-8")
        record.update(candidate_sha256=hashlib.sha256((out/"candidate.py.txt").read_bytes()).hexdigest(),usage=result.get("usage"),timings=result.get("timings"),finish_reason=result["choices"][0].get("finish_reason"),candidate_state="syntax-valid; awaiting independent review")
    except Exception as exc:
        record.update(error=str(exc),request_seconds=time.monotonic()-t)
    record["wall_seconds"]=time.monotonic()-start
    (out/"repair-result.json").write_text(json.dumps(record,indent=2),encoding="utf-8")
    print(json.dumps(record,indent=2),flush=True)
    return 1 if "error" in record else 0
if __name__=="__main__":
    raise SystemExit(main())

