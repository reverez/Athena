"""Score one manually reviewed interval implementation without touching the active run."""
import argparse
import hashlib
import json
import pathlib
import random
import time
ROOT=pathlib.Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description="Score a manually reviewed, hash-pinned lab candidate")
parser.add_argument("--run",default="strata-dflash2-65536-20261203-184250-hermes-q4_0")
parser.add_argument("--candidate",choices=("fixture/coverage_minutes.py","candidate.py.txt"),default="fixture/coverage_minutes.py")
parser.add_argument("--sha256",default="e04e67a0bf9820110066646062576c0cb1e11d871ef1af4d51233c6622898054")
args=parser.parse_args()
RUN=(ROOT/"experiments"/args.run).resolve()
if RUN.parent!=(ROOT/"experiments").resolve() or not RUN.is_dir():
    raise SystemExit("Expected a lab experiment")
candidate=(RUN/args.candidate).read_bytes()
digest=hashlib.sha256(candidate).hexdigest()
if digest!=args.sha256.lower():
    raise SystemExit("Candidate changed since human-readable review; inspect again before executing.")
# Only the explicitly reviewed, hash-pinned function is evaluated; no imported fixture code.
namespace={}
exec(compile(candidate,"reviewed-candidate","exec"),namespace)
f=namespace["covered_minutes"]
def oracle(pairs):
    if any(b<a for a,b in pairs):
        raise ValueError("reversed")
    return len({i for a,b in pairs for i in range(a,b)})
cases=[
    [(8,12),(2,9)],[(2,4),(8,12)],[],
    [(8,9),(1,10),(3,3)],[(4,7),(1,4),(4,7)],
    [(-5,0),(-2,2),(5,6)],[(6,6),(1,1)],[(2,4),(5,1)]
]
rng=random.Random(182936)
for _ in range(500):
    pairs=[]
    for _ in range(rng.randrange(0,25)):
        a,b=rng.randrange(-50,51),rng.randrange(-50,51)
        pairs.append((min(a,b),max(a,b)))
    rng.shuffle(pairs)
    cases.append(pairs)
for _ in range(50):
    a=rng.randrange(-30,30)
    cases.append([(a,a-1),(0,3)])
failures=[]
start=time.perf_counter()
for idx,pairs in enumerate(cases):
    original=pairs[:]
    try:
        expected=oracle(pairs)
    except ValueError:
        expected="ValueError"
    for mode in ("list","iterator"):
        try:
            actual=f(pairs if mode=="list" else iter(pairs))
        except ValueError:
            actual="ValueError"
        except Exception as exc:
            actual=type(exc).__name__
        if actual!=expected or pairs!=original:
            failures.append({"case":idx,"mode":mode,"expected":expected,"actual":actual,"pairs":original,"unchanged":pairs==original})
result={"schema":1,"candidate_sha256":digest,"run":RUN.name,"scope":"independent review of intermediate snapshot, not final agent completion","seed":182936,"cases":len(cases),"checks":len(cases)*2,"passed_checks":len(cases)*2-len(failures),"elapsed_seconds":time.perf_counter()-start,"failures":failures}
out=ROOT/"experiments"/("hermes-64k-independent-candidate-audit.json" if args.candidate=="fixture/coverage_minutes.py" and args.run=="strata-dflash2-65536-20261203-184250-hermes-q4_0" else args.run+"-independent-candidate-audit.json")
out.write_text(json.dumps(result,indent=2),encoding="utf-8")
print(json.dumps(result,indent=2))

