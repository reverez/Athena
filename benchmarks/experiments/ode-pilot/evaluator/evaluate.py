"""Pinned evaluator for the ODE integrator pilot. Standard library only (psutil optional, for memory only).

    python evaluate.py --candidate DIR --seed N --result FILE

For each seed it draws TRAJECTORIES damped harmonic oscillators (frequency, damping ratio, initial state) and
integrates them with the candidate's sim.py and config.json up to T_END. The correctness reference is the closed-form
solution computed here, independently of the candidate. Metrics:
  rhs_evals      right-hand-side calls counted by this evaluator (deterministic cost, primary metric)
  max_rel_error  worst |x - exact| / amplitude over the trajectories (gated in the spec)
  finite         every result is a finite number
  sim_ms         measured wall time of the integration (machine-dependent, reported, never decided on)
  peak_wset_mib  peak working set of this process, when psutil is available (resource evidence only)
"""
import argparse
import importlib.util
import json
import math
import random
import time
from pathlib import Path

T_END = 10.0
TRAJECTORIES = 8


def cases(seed):
    rng = random.Random(seed)
    return [(rng.uniform(0.5, 3.0), rng.uniform(0.02, 0.3), rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0))
            for _ in range(TRAJECTORIES)]


def exact(w, z, x0, v0, t):
    a = z * w
    wd = w * math.sqrt(1.0 - z * z)
    return math.exp(-a * t) * (x0 * math.cos(wd * t) + (v0 + a * x0) / wd * math.sin(wd * t))


def load_sim(candidate):
    spec = importlib.util.spec_from_file_location("candidate_sim", Path(candidate, "sim.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def evaluate(candidate, seed):
    sim = load_sim(candidate)
    method, steps = sim.load_config(candidate)
    calls = [0]
    worst, finite = 0.0, True
    t0 = time.perf_counter()
    for w, z, x0, v0 in cases(seed):
        def rhs(x, v, w=w, z=z):
            calls[0] += 1
            return v, -2.0 * z * w * v - w * w * x
        x, _ = sim.integrate(rhs, x0, v0, T_END, method, steps)
        finite = finite and isinstance(x, float) and math.isfinite(x)
        amp = math.hypot(x0, v0 / w)
        err = abs(x - exact(w, z, x0, v0, T_END)) / amp if finite else math.inf
        worst = max(worst, err)
    sim_ms = (time.perf_counter() - t0) * 1000.0
    metrics = {"rhs_evals": calls[0], "max_rel_error": worst if math.isfinite(worst) else 1e300,
               "finite": finite, "sim_ms": round(sim_ms, 3), "method": method, "steps": steps}
    try:
        import psutil
        mem = psutil.Process().memory_info()
        metrics["peak_wset_mib"] = round(getattr(mem, "peak_wset", mem.rss) / 2**20, 3)
    except Exception:
        pass
    return metrics


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--result", required=True)
    a = ap.parse_args(argv)
    Path(a.result).write_text(json.dumps({"metrics": evaluate(a.candidate, a.seed)}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
