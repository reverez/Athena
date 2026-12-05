"""Evaluate only individually reviewed, exact-byte pinned repair candidates."""
import argparse
import copy
import hashlib
import itertools
import json
import pathlib
import random
ROOT=pathlib.Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument("--run",required=True)
p.add_argument("--task",choices=("interval","topology","rolling"),required=True)
p.add_argument("--sha256",required=True)
p.add_argument("--seed",type=int,default=182936)
a=p.parse_args()
run=(ROOT/"experiments"/a.run).resolve()
if run.parent!=(ROOT/"experiments").resolve():
    raise SystemExit("Invalid run directory")
candidate=(run/a.task/"candidate.py.txt").read_bytes()
digest=hashlib.sha256(candidate).hexdigest()
if digest!=a.sha256.lower():
    raise SystemExit("Hash mismatch: review candidate first")
ns={}
exec(compile(candidate,"reviewed-candidate","exec"),ns)
rng=random.Random(a.seed)
cases=[]
if a.task=="interval":
    f=ns["covered_minutes"]
    pairs=[[(8,12),(2,9)],[(2,4),(8,12)],[],[(8,9),(1,10),(3,3)],[(4,7),(1,4),(4,7)],[(-5,0),(-2,2),(5,6)],[(6,6),(1,1)],[(2,4),(5,1)]]
    for _ in range(500):
        items=[]
        for _ in range(rng.randrange(0,25)):
            x,y=rng.randrange(-50,51),rng.randrange(-50,51)
            items.append((min(x,y),max(x,y)))
        rng.shuffle(items)
        pairs.append(items)
    for _ in range(50):
        x=rng.randrange(-30,30)
        pairs.append([(x,x-1),(0,3)])
    for items in pairs:
        expected="ValueError" if any(y<x for x,y in items) else len({n for x,y in items for n in range(x,y)})
        for mode in ("list","iterator"):
            cases.append((items,mode,expected))
elif a.task=="topology":
    f=ns["topological_order"]
    graphs=[{},{"a":["z"],"z":[]},{"c":[],"a":[],"b":["a"]},{"a":["a"]},{"a":["missing"]},{"a":["b"],"b":["a"]},{"a":["b","b"],"b":[]}]
    for _ in range(240):
        names=list("abcdef"[:rng.randint(1,6)])
        perm=names[:];rng.shuffle(perm)
        graph={n:[] for n in names}
        for i,n in enumerate(perm):
            for dep in perm[:i]:
                if rng.random()<.4:
                    graph[n].extend([dep]*rng.randint(1,3))
        if rng.random()<.3:
            graph[rng.choice(names)].append(rng.choice(names+["missing"]))
        graphs.append(graph)
    for graph in graphs:
        expected="ValueError"
        # Independent exhaustive lexicographic permutation oracle (at most 6!).
        if all(d in graph for deps in graph.values() for d in deps):
            for order in itertools.permutations(sorted(graph)):
                pos={name:i for i,name in enumerate(order)}
                if all(pos[d]<pos[n] for n,deps in graph.items() for d in deps):
                    expected=list(order)
                    break
        cases.append((graph,"dictionary",expected))
else:
    f=ns["rolling_max"]
    inputs=[([],1),([1,3,2,5,4],3),([-4,-2,-8],2),([1],0),([1],-2),([2,2],1),([1],5)]
    for _ in range(220):
        values=[rng.randrange(-40,41) for _ in range(rng.randint(0,30))]
        k=rng.randint(-2,len(values)+4)
        inputs.append((values,k))
    for values,k in inputs:
        expected="ValueError" if k<=0 else [max(values[i:i+k]) for i in range(len(values)-k+1)]
        for mode in ("list","tuple","iterator","generator","map"):
            cases.append(((values,k),mode,expected))
failures=[]
passed=0
for i,(data,mode,expected) in enumerate(cases):
    data=copy.deepcopy(data)
    before=copy.deepcopy(data)
    try:
        if a.task=="interval":
            actual=f(data if mode=="list" else iter(data))
        elif a.task=="topology":
            actual=f(data)
        else:
            values,k=data
            source={"list":lambda:values,"tuple":lambda:tuple(values),"iterator":lambda:iter(values),"generator":lambda:(x for x in values),"map":lambda:map(int,values)}[mode]()
            actual=f(source,k)
    except Exception as exc:
        actual=type(exc).__name__
    if actual==expected and data==before:
        passed+=1
    else:
        failures.append({"index":i,"mode":mode,"input":before,"expected":expected,"actual":actual,"mutated":data!=before})
report={"seed":a.seed,"run":a.run,"task":a.task,"sha256":digest,"checks":len(cases),"passed":passed,"failed":len(failures),"pass":not failures,"failure_examples":failures[:8]}
(run/a.task/("independent-score.json" if a.seed==182936 else f"independent-score-seed-{a.seed}.json")).write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps(report,indent=2))
