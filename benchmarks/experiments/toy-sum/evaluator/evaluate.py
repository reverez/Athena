"""Hash-pinned evaluator for the toy-sum experiment fixture. Standard library only, deterministic.

    python evaluate.py --candidate DIR --seed N --result FILE

Loads DIR/solver.py from source (never from a cached import), runs it on seeded data and writes
{"metrics": {"ops": work units, "correct": 1|0, "n": items}} to FILE. A solver exception propagates, so the run
exits non-zero and the engine records a crash.
"""
import argparse
import json
import random
from pathlib import Path


class Counter:
    def __init__(self):
        self.n = 0

    def tick(self, k=1):
        self.n += k


def data(seed, n=60):
    rng = random.Random(seed)
    return [rng.randint(-1000, 1000) for _ in range(n)]


def evaluate(candidate, seed):
    src = Path(candidate, "solver.py")
    ns = {"__name__": "candidate_solver", "__file__": str(src)}
    exec(compile(src.read_text(encoding="utf-8"), str(src), "exec"), ns)
    xs = data(seed)
    counter = Counter()
    got = ns["solve"](list(xs), counter)
    return {"ops": counter.n, "correct": 1 if got == sum(xs) else 0, "n": len(xs)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--result", required=True)
    a = ap.parse_args(argv)
    metrics = evaluate(a.candidate, a.seed)
    Path(a.result).write_text(json.dumps({"metrics": metrics}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
