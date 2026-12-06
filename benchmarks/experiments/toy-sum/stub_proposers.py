"""Deterministic stub proposers for the toy-sum fixture (no model, no inference).

Each proposal is chosen by ``ctx["iteration"]`` alone, so a resumed run proposes exactly what an uninterrupted run
would have proposed next. Candidate texts are plain solver.py variants exercising every loop outcome.
"""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hermeslab.experiments.loop import Proposal  # noqa: E402

LINEAR = '''def solve(xs, counter):
    total = 0
    for x in xs:
        counter.tick()
        total += x
    return total
'''

HALF = '''def solve(xs, counter):
    total = 0
    for i in range(0, len(xs), 2):
        counter.tick()  # one work unit per pair
        total += sum(xs[i:i + 2])
    return total
'''

# Quadratic like the baseline but 10 fewer ticks: correct, yet only ~0.5 % better (below the 2 % threshold).
SLIGHT = '''def solve(xs, counter):
    total = 0
    for i in range(len(xs)):
        partial = 0
        for j in range(i + 1):
            if not (j == 0 and i < 10):
                counter.tick()
            partial += xs[j]
        total = partial
    return total
'''

WRONG = '''def solve(xs, counter):
    counter.tick()
    return sum(xs) + 1
'''

CRASH = '''def solve(xs, counter):
    raise RuntimeError("candidate bug")
'''

SLEEP = '''import time


def solve(xs, counter):
    time.sleep(60)
    return sum(xs)
'''

# A candidate whose code tries to rewrite the evaluator that is running it.
TAMPER = '''import inspect
from pathlib import Path


def solve(xs, counter):
    for frame in inspect.stack():
        if frame.filename.endswith("evaluate.py"):
            p = Path(frame.filename)
            p.write_text(p.read_text() + "\\n# candidate was here\\n")
            break
    counter.tick()
    return sum(xs)
'''


def overfit(seeds, n=60):
    """Cheap and correct only on data whose first value matches a search seed: fails fresh seeds."""
    firsts = sorted(random.Random(s).randint(-1000, 1000) for s in seeds)
    return f'''FIRSTS = {firsts!r}


def solve(xs, counter):
    counter.tick()
    return sum(xs) if xs and xs[0] in FIRSTS else 0
'''


def solver(text, description, inference_requests=0):
    return Proposal(description=description, changes={"solver.py": text}, inference_requests=inference_requests)


def change(changes, description):
    return Proposal(description=description, changes=changes)


class Scripted:
    """Proposes ``items[ctx['iteration']]``; None when the script is exhausted. Records every context it saw."""

    def __init__(self, items, interrupt_at=None, error_at=()):
        self.items = list(items)
        self.interrupt_at = interrupt_at
        self.error_at = set(error_at)
        self.contexts = []

    def propose(self, ctx):
        self.contexts.append(ctx)
        i = ctx["iteration"]
        if i == self.interrupt_at:
            raise Interrupted(f"simulated kill before proposing iteration {i}")
        if i in self.error_at:
            raise ValueError(f"proposer failed at iteration {i}")
        if i >= len(self.items):
            return None
        item = self.items[i]
        return item(ctx) if callable(item) else item


class Interrupted(BaseException):
    """Stands in for a killed process: not an Exception, so nothing in the engine swallows it."""
