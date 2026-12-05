import argparse
import ast
import datetime
import json
import operator
import pathlib
import random
import re
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
CMP = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
       ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}

def interpret(node, x):
    # Interpret a tiny AST subset; never execute generated Python.
    if isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) <= 10000:
        result = node.value
    elif isinstance(node, ast.Name) and node.id == "x":
        result = x
    elif isinstance(node, ast.BinOp) and type(node.op) in OPS:
        result = OPS[type(node.op)](interpret(node.left, x), interpret(node.right, x))
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        result = -interpret(node.operand, x)
    elif isinstance(node, ast.IfExp):
        result = interpret(node.body if interpret(node.test, x) else node.orelse, x)
    elif isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in CMP:
        result = CMP[type(node.ops[0])](interpret(node.left, x), interpret(node.comparators[0], x))
    else:
        raise ValueError("unsupported AST node: " + type(node).__name__)
    if not isinstance(result, int) or abs(result) > 10**12:
        raise ValueError("numeric limit exceeded")
    return result

def parse_function(text):
    text = text.strip()
    match = re.fullmatch(r"'''(?:python)?\s*(.*?)\s*'''", text, flags=re.S)
    if match:
        text = match.group(1)
    # Accept ordinary Markdown code fences without embedding backticks here.
    fence = chr(96) * 3
    if text.startswith(fence) and text.endswith(fence):
        text = text[3:-3].strip()
        if text.startswith("python"):
            text = text[6:].lstrip()
    if len(text) > 8192:
        raise ValueError("response too long")
    tree = ast.parse(text)
    if len(list(ast.walk(tree))) > 300 or len(tree.body) != 1:
        raise ValueError("unexpected AST structure")
    f = tree.body[0]
    if not isinstance(f, ast.FunctionDef) or f.name != "transform" or f.decorator_list:
        raise ValueError("expected transform function")
    args = f.args
    if [a.arg for a in args.args] != ["x"] or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg or args.defaults:
        raise ValueError("expected one positional parameter x")
    if len(f.body) != 1 or not isinstance(f.body[0], ast.Return):
        raise ValueError("expected exactly one return expression")
    expr = f.body[0].value
    allowed = (ast.Constant, ast.Name, ast.Load, ast.BinOp, ast.UnaryOp, ast.IfExp, ast.Compare, ast.USub, *OPS.keys(), *CMP.keys())
    for node in ast.walk(expr):
        if not isinstance(node, allowed):
            raise ValueError("disallowed AST node: " + type(node).__name__)
        if isinstance(node, ast.Name) and node.id != "x":
            raise ValueError("disallowed name")
    return expr

def request(url, payload=None, timeout=120):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=timeout) as resp:
        return json.load(resp)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--seed", type=int, default=7331)
    ap.add_argument("--cases", type=int, choices=range(1, 11), default=3)
    ap.add_argument("--level", type=int, choices=(1, 2, 3), default=2)
    args = ap.parse_args()
    endpoint = f"http://127.0.0.1:{args.port}/v1"
    model = request(endpoint + "/models")["data"][0]["id"]
    rng = random.Random(args.seed)
    results = []
    for i in range(args.cases):
        a,b,c,d,k = [rng.randrange(2, 10) for _ in range(5)]
        cutoff = rng.randrange(-10, 11)
        if args.level == 1:
            task = f"Return {a} times x plus {b}."
            reference = lambda x: a*x+b
        elif args.level == 2:
            task = f"If x is less than {cutoff}, return {a} times x minus {b}; otherwise return x modulo {c}, plus {d}."
            reference = lambda x: a*x-b if x<cutoff else x%c+d
        else:
            task = f"If x modulo {k} equals zero, return {a} times x plus {b}; otherwise if x is less than {cutoff}, return x modulo {c}, minus {d}; otherwise return x times x minus {a}."
            reference = lambda x: a*x+b if x%k==0 else x%c-d if x<cutoff else x*x-a
        prompt = "Write Python code defining exactly one function transform(x) with exactly one return expression. Use only integer arithmetic, comparisons, modulo and conditional expressions. No imports, calls, assignments or explanations. Python modulo semantics apply. " + task
        payload = {"model": model, "messages":[{"role":"user","content":prompt}],
                   "temperature":0,"max_tokens":1024,"stream":False}
        start = time.perf_counter()
        record = {"case":i,"prompt":prompt}
        try:
            response = request(endpoint+"/chat/completions",payload)
            answer = response["choices"][0]["message"]["content"] or ""
            record.update(answer=answer,usage=response.get("usage"),timings=response.get("timings"))
            expr = parse_function(answer)
            hidden = list(range(-25,26)) + [rng.randrange(-500,501) for _ in range(25)]
            correct = sum(interpret(expr, x) == reference(x) for x in hidden)
            record.update(hiddenTests=len(hidden),correctTests=correct,passed=correct==len(hidden))
        except Exception as error:
            record.update(passed=False,error=str(error))
        record["seconds"] = time.perf_counter()-start
        results.append(record)
    timestamp=datetime.datetime.now(datetime.timezone.utc)
    report={"schema":1,"domain":"restricted-python-synthesis","model":model,"level":args.level,"seed":args.seed,"passed":sum(r["passed"] for r in results),"cases":len(results),"timestamp":timestamp.isoformat(),"results":results}
    path=ROOT/"experiments"/("rief-code-"+timestamp.strftime("%Y%m%d-%H%M%S-%f")+".json")
    path.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))

if __name__ == "__main__":
    main()
