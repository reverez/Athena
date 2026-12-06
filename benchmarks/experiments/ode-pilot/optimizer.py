"""Conventional, deterministic proposer for the ODE pilot: geometric descent, then bisection, per integrator.

No model and no inference. The proposer sees what the engine hands every proposer: metric summaries of earlier
candidates and the permitted source file. It never sees the evaluator, the gate thresholds or the seeds. It only
learns whether each candidate it proposed was feasible (kept, or discarded as not cheaper enough) or infeasible
(failed a gate, crashed or was invalid).

Search, for each integrator in turn (cost of one step = right-hand-side calls per step, ORDER):
  1. Probe half the current best cost. While feasible, halve again (geometric descent).
  2. If the first probe fails, probe the largest step count that would still beat the best by the acceptance
     threshold. If that fails too, the integrator cannot help (under the monotonicity assumption): skip it.
  3. Bisect geometrically between the last infeasible and the last feasible step count until they are within
     TOLERANCE_RATIO of each other or adjacent.
Assumption: the error falls monotonically as the step count grows. That holds for these stable fixed-step methods
on this problem family; elsewhere a non-monotone error would make the search miss feasible points (stated in the
report as a limitation, not hidden).

Resumable by construction: ``propose`` replays the whole search from ``ctx["history"]``, so a fresh proposer after
a crash proposes exactly what the interrupted one would have.
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hermeslab.experiments.loop import Proposal  # noqa: E402

ORDER = {"euler": 1, "midpoint": 2, "rk4": 4}
METHODS = ("rk4", "midpoint", "euler")  # higher order first: the hypothesis under test
TOLERANCE_RATIO = 1.05


def search(base_method, base_steps, min_improvement_pct, methods=METHODS, tolerance=TOLERANCE_RATIO):
    """Generator of (method, steps, why); send True (feasible) or False (infeasible) after each proposal."""
    best = ORDER[base_method] * base_steps
    tried = {(base_method, base_steps)}
    factor = 1.0 - min_improvement_pct / 100.0

    def cap(m):  # largest step count whose cost still beats the best by the acceptance threshold
        return math.floor((best * factor - 1e-9) / ORDER[m])

    for m in methods:
        lo, hi = 0, None
        s = min(best // (2 * ORDER[m]), cap(m))
        while s >= 1 and (m, s) not in tried:
            tried.add((m, s))
            if (yield m, s, "geometric descent: half the best cost"):
                hi, best = s, min(best, ORDER[m] * s)
                s //= 2
            else:
                lo = s
                break
        if hi is None:
            s = cap(m)
            if s <= lo or s < 1 or (m, s) in tried:
                continue
            tried.add((m, s))
            if not (yield m, s, "largest step count that could still beat the best"):
                continue  # infeasible even at the cheapest useful cost: this method cannot improve
            hi, best = s, min(best, ORDER[m] * s)
        while hi - lo > 1 and hi > tolerance * max(lo, 1):
            mid = min(max(round(math.sqrt(max(lo, 1) * hi)), lo + 1), hi - 1)
            if (m, mid) in tried:
                break
            tried.add((m, mid))
            if (yield m, mid, f"bisection between {lo} (infeasible) and {hi} (feasible)"):
                hi, best = mid, min(best, ORDER[m] * mid)
            else:
                lo = mid


def feasible(entry):
    """Feasibility of one earlier candidate from the engine's history summary."""
    if entry.get("status") == "keep":
        return True
    reason = entry.get("reason") or ""
    return entry.get("status") == "discard" and reason.startswith("improvement ")  # passed gates, not cheaper enough


def config_text(method, steps):
    return json.dumps({"method": method, "steps": steps}) + "\n"


class BisectionProposer:
    def __init__(self, baseline_config, min_improvement_pct, methods=METHODS):
        cfg = json.loads(baseline_config) if isinstance(baseline_config, str) else baseline_config
        self.base = (cfg["method"], cfg["steps"])
        self.threshold = min_improvement_pct
        self.methods = tuple(methods)
        self.contexts = []  # retained for audits and tests

    def plan(self, history):
        gen = search(*self.base, self.threshold, self.methods)
        try:
            step = next(gen)
            for entry in history:
                step = gen.send(feasible(entry))
        except StopIteration:
            return None
        return step

    def propose(self, ctx):
        self.contexts.append(ctx)
        step = self.plan(ctx["history"])
        if step is None:
            return None
        method, steps, why = step
        return Proposal(description=f"{method} with {steps} steps ({why})",
                        changes={"config.json": config_text(method, steps)}, inference_requests=0)
