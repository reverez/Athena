"""Local code repair suite: known baseline plus held-out tasks; generation only."""
import argparse
import ast
import hashlib
import json
import pathlib
import subprocess
import sys
import time
import urllib.request

ROOT=pathlib.Path(__file__).resolve().parents[1]
TASKS={
    "topology":{
        "source":'''def topological_order(graph):
    return sorted(graph)
''',
        "public":'''import unittest
from solution import topological_order
class Public(unittest.TestCase):
    def test_dependency(self):
        self.assertEqual(topological_order({"a":["z"],"z":[]}),["z","a"])
    def test_tiebreak(self):
        self.assertEqual(topological_order({"c":[],"a":[],"b":["a"]}),["a","b","c"])
    def test_empty(self):
        self.assertEqual(topological_order({}),[])
''',
        "contract":"Implement topological_order(graph). graph is a dictionary mapping string task names to lists of prerequisite task names. Return a list of all tasks in prerequisite-first order, choosing the lexicographically smallest currently available task each step. Repeated prerequisites count once. Raise ValueError for any missing prerequisite or cycle (including self cycles). Do not mutate the input. Empty graph returns []. Standard library only."
    },
    "rolling":{
        "source":'''def rolling_max(values, k):
    return [max(values[i:i+k]) for i in range(len(values)-k)]
''',
        "public":'''import unittest
from solution import rolling_max
class Public(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(rolling_max([1,3,2,5,4],3),[3,5,5])
    def test_iterator(self):
        self.assertEqual(rolling_max(iter([-4,-2,-8]),2),[-2,-2])
    def test_invalid(self):
        with self.assertRaises(ValueError):
            rolling_max([1],0)
''',
        "contract":"Implement rolling_max(values,k). values is any finite iterable of integers, including one-shot iterators. Return the list of maxima for every complete consecutive window of k elements in order. Raise ValueError if k<=0. If k exceeds the length return []; k=1 returns the input values as a new list. Do not mutate input. Standard library only."
    }
}
def clean(answer):
    answer=answer.strip()
    fence=chr(96)*3
    if answer.startswith(fence) and answer.endswith(fence):
        answer=answer[3:-3].strip()
        if answer.startswith("python"):
            answer=answer[6:].lstrip()
    ast.parse(answer)
    return answer

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=18080)
    p.add_argument("--output",type=pathlib.Path,required=True)
    p.add_argument("--tasks",nargs="+",choices=["interval",*TASKS],default=["interval","topology","rolling"])
    p.add_argument("--timeout",type=int,default=180)
    p.add_argument("--feedback-run",help="Prior lab suite containing reviewed failure scores")
    args=p.parse_args()
    out=args.output.resolve()
    if out.parent!=(ROOT/"experiments").resolve() or not out.is_dir():
        raise SystemExit("Expected existing experiment directory")
    endpoint=f"http://127.0.0.1:{args.port}/v1"
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def request(path,body=None,timeout=10):
        data=None if body is None else json.dumps(body).encode()
        req=urllib.request.Request(endpoint+path,data=data,headers={"Content-Type":"application/json"})
        with client.open(req,timeout=timeout) as response:
            return json.load(response)
    model=request("/models")["data"][0]["id"]
    results=[]
    for name in args.tasks:
        sub=out/name
        sub.mkdir()
        if name=="interval":
            prompt=(ROOT/"experiments"/"strata-dflash2-4096-20261203-191127-repair"/"repair-prompt.txt").read_text(encoding="utf-8")
        else:
            task=TASKS[name]
            work=sub/"fixture"
            work.mkdir()
            (work/"solution.py").write_text(task["source"],encoding="utf-8")
            (work/"test_solution.py").write_text(task["public"],encoding="utf-8")
            red=subprocess.run([sys.executable,"-B","-m","unittest","-v"],cwd=work,capture_output=True,text=True,timeout=20)
            (sub/"public-before.log").write_text(red.stdout+red.stderr,encoding="utf-8")
            if red.returncode!=1:
                raise RuntimeError("Fixture not red: "+name)
            prompt=("Repair the function. Return only complete Python source, no explanations or test modifications.\n"+
                task["contract"]+"\nSOURCE:\n"+task["source"]+"\nPUBLIC TESTS:\n"+task["public"]+
                "\nFAILING OUTPUT:\n"+(red.stdout+red.stderr)[-1800:])
        if args.feedback_run:
            prior=(ROOT/"experiments"/args.feedback_run).resolve()
            if prior.parent!=(ROOT/"experiments").resolve():
                raise SystemExit("Invalid prior run")
            score=json.loads((prior/name/"independent-score.json").read_text(encoding="utf-8"))
            prev=(prior/name/"candidate.py.txt").read_bytes()
            if score["pass"] or hashlib.sha256(prev).hexdigest()!=score["sha256"]:
                raise RuntimeError("Feedback requires a reviewed failed candidate")
            example=score["failure_examples"][0]
            prompt += ("\nPREVIOUS ATTEMPT:\n"+prev.decode("utf-8")+
                       "\nONE VERIFIED COUNTEREXAMPLE (mode indicates input type):\n"+
                       json.dumps(example)+"\nCorrect the previous attempt for all requirements. Return only source.")
        (sub/"prompt.txt").write_text(prompt,encoding="utf-8")
        record={"task":name,"model":model,"state":"unreviewed"}
        t=time.monotonic()
        try:
            response=request("/chat/completions",{"model":model,"messages":[{"role":"user","content":prompt}],"temperature":0,"max_tokens":1536,"stream":False,"chat_template_kwargs":{"enable_thinking":False}},timeout=args.timeout)
            record["request_seconds"]=time.monotonic()-t
            (sub/"response.json").write_text(json.dumps(response,indent=2),encoding="utf-8")
            choice=response["choices"][0]
            record.update(usage=response.get("usage"),timings=response.get("timings"),finish_reason=choice.get("finish_reason"))
            answer=clean(choice["message"].get("content") or "")
            candidate=sub/"candidate.py.txt"
            candidate.write_text(answer,encoding="utf-8")
            record.update(sha256=hashlib.sha256(candidate.read_bytes()).hexdigest(),state="syntax-valid; review required")
        except Exception as exc:
            record.update(error=str(exc),request_seconds=time.monotonic()-t)
        results.append(record)
        (out/"suite-result.json").write_text(json.dumps({"model":model,"results":results},indent=2),encoding="utf-8")
        print(json.dumps(record),flush=True)
    return 0
if __name__=="__main__":
    raise SystemExit(main())
