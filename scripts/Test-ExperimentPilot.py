"""Offline tests for the #24 experiment pilot (ODE integrator cost) on the integrated experiment engine.

Portable: no model, no inference, no network, no lease. Runs on temporary copies of
benchmarks/experiments/ode-pilot with the conventional optimizer as proposer. Most runs use an in-process executor
(same evaluator code, fresh module per call); the last section runs the real pilot runner through hermeslab.sandbox.

Covers: committed pins; optimizer correctness against a known oracle, termination and replay; positive run
(baseline, retained and rejected candidates, fresh-seed reproduction, promotion as a recommendation only);
negative control (no-improvement reported); proposer isolation from evaluator, gates and seeds; deterministic
digest across runs; resume after a kill; no writes outside the run directory; report contents.
"""
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import traceback
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PILOT = ROOT / "benchmarks" / "experiments" / "ode-pilot"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PILOT))
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="experiment-pilot-test-"))
os.environ["HERMESLAB_STATE"] = str(TMP / "state")

from hermeslab.experiments import __main__ as cli  # noqa: E402
from hermeslab.experiments import hashing, ledger, spec as specmod  # noqa: E402
import optimizer  # noqa: E402

pilot = runpy.run_path(str(HERE / "Invoke-ExperimentPilot.py"), run_name="pilot_module")
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def inproc_executor(command, cwd, timeout_s, memory_mib, max_processes, log_path):
    script = next(c for c in command if c.endswith("evaluate.py"))
    args = command[command.index(script) + 1:]
    with open(log_path, "w", encoding="utf-8") as log:
        try:
            rc = runpy.run_path(script, run_name="pinned_evaluator")["main"](args)
        except Exception:
            log.write(traceback.format_exc())
            rc = 1
    return {"returncode": rc, "timed_out": False, "seconds": 0.0}


_n = [0]


def fixture():
    _n[0] += 1
    base = TMP / f"w{_n[0]:02d}"
    shutil.copytree(PILOT, base / "fx", ignore=shutil.ignore_patterns("__pycache__"))
    return base


class Interrupted(BaseException):
    pass


class Dying(optimizer.BisectionProposer):
    def __init__(self, *a, die_at, **k):
        super().__init__(*a, **k)
        self.die_at = die_at

    def propose(self, ctx):
        if ctx["iteration"] == self.die_at:
            raise Interrupted("simulated kill")
        return super().propose(ctx)


# ---------------------------------------------------------------------------------------------------------------
print("== fixture and pins")
for name in ("spec.json", "spec-negative.json"):
    with redirect_stdout(io.StringIO()):
        check(f"{name} validates and its pins match the committed trees", cli.main(["validate", str(PILOT / name)]) == 0)
pos = specmod.load(PILOT / "spec.json")
neg = specmod.load(PILOT / "spec-negative.json")
check("both specs share one evaluator pin", pos["spec"]["evaluator"]["hash"] == neg["spec"]["evaluator"]["hash"])
check("only config.json is permitted; sim.py prohibited",
      pos["spec"]["permitted_paths"] == ["config.json"] and pos["spec"]["prohibited_paths"] == ["sim.py"])
check("budgets are finite and inference-free", pos["spec"]["budget"]["inference_requests"] == 0
      and pos["spec"]["budget"]["evaluations"] <= 100)
check("reproduction seeds are fresh", not set(pos["spec"]["seeds"]["search"]) & set(pos["spec"]["seeds"]["reproduction"]))

print("== optimizer (oracle)")


def drive(base, threshold, minimum, limit=100):
    """Run the search against an oracle: feasible iff steps >= minimum[method]. Returns proposals."""
    gen = optimizer.search(*base, threshold)
    out = []
    try:
        step = next(gen)
        while len(out) < limit:
            out.append(step[:2])
            step = gen.send(step[1] >= minimum[step[0]])
    except StopIteration:
        pass
    return out


oracle = {"rk4": 185, "midpoint": 7340, "euler": 10**9}
props = drive(("midpoint", 8000), 2.0, oracle)
feas = [p for p in props if p[1] >= oracle[p[0]]]
best = min(feas, key=lambda p: optimizer.ORDER[p[0]] * p[1])
check("finds the true minimum within the tolerance ratio", best[0] == "rk4"
      and oracle["rk4"] <= best[1] <= oracle["rk4"] * optimizer.TOLERANCE_RATIO, best)
check("terminates with a bounded number of proposals", len(props) <= 20, len(props))
check("never repeats a proposal or the baseline", len(set(props)) == len(props) and ("midpoint", 8000) not in props)
cost = [optimizer.ORDER[m] * s for m, s in props]
running = optimizer.ORDER["midpoint"] * 8000
ok = True
for (m, s), c in zip(props, cost):
    ok = ok and c <= running * 0.98
    if s >= oracle[m]:
        running = min(running, c)
check("every proposal could beat the running best by the acceptance threshold", ok)
negp = drive(("rk4", 185), 2.0, oracle)
check("negative control: every proposal is infeasible, one or two probes per method",
      all(s < oracle[m] for m, s in negp) and 3 <= len(negp) <= 6, negp)
p = optimizer.BisectionProposer('{"method": "midpoint", "steps": 8000}\n', 2.0)
hist = []
for m, s in props[:5]:
    hist.append({"status": "keep" if s >= oracle[m] else "discard",
                 "reason": "improves" if s >= oracle[m] else "gates failed: max_rel_error"})
check("replay from history reproduces the next proposal", p.plan(hist)[:2] == props[5])
check("below-threshold discards count as feasible",
      optimizer.feasible({"status": "discard", "reason": "improvement 1.0% below threshold 2.0%"})
      and not optimizer.feasible({"status": "discard", "reason": "gates failed: max_rel_error"})
      and not optimizer.feasible({"status": "crash", "reason": "timeout"}))

print("== report: gates_passed_all needs every scheduled repeat")
summ = pilot["_repeats_summary"]
ok_rep = {"status": "ok", "seed": 1, "gates_passed": True, "metrics": {"rhs_evals": 10, "max_rel_error": 1e-6}}
fail_rep = {**ok_rep, "gates_passed": False}
crash_rep = {"status": "crash", "seed": 3, "reason": "exit code 1"}
check("all scheduled repeats ok and passing -> true", summ([ok_rep] * 3, 3)["gates_passed_all"] is True)
check("mixed: passing repeats plus a crash -> false", summ([ok_rep, ok_rep, crash_rep], 3)["gates_passed_all"] is False)
check("mixed: passing then crash ends the phase early -> false", summ([ok_rep, crash_rep], 3)["gates_passed_all"] is False)
check("one repeat failing its gate -> false", summ([ok_rep, fail_rep, ok_rep], 3)["gates_passed_all"] is False)
check("fewer repeats than scheduled -> false", summ([ok_rep] * 2, 3)["gates_passed_all"] is False)
check("no repeats (invalid candidate) -> false", summ([], 3)["gates_passed_all"] is False)
check("spread still computed over the successful repeats", summ([ok_rep, crash_rep], 3)["rhs_evals"]["n"] == 1)

# ---------------------------------------------------------------------------------------------------------------
print("== positive run (in-process executor)")
repo_before = {d: hashing.tree_hash(ROOT / d) for d in ("hermeslab", "benchmarks/experiments")}
b1 = fixture()
r1 = specmod.load(b1 / "fx" / "spec.json")
prop1 = optimizer.BisectionProposer((r1["baseline_dir"] / "config.json").read_text(encoding="utf-8"), 2.0)
s1, rep1 = pilot["run_pilot"](b1 / "fx" / "spec.json", b1 / "run", executor=inproc_executor, proposer=prop1)
check("decision promote, rk4 at the 185-step boundary", s1["decision"] == "promote"
      and rep1["best_config"] == {"method": "rk4", "steps": 185}, rep1["best_config"])
check("baseline evaluated first with all gates passing",
      rep1["baseline"]["ok"] == 3 and rep1["baseline"]["gates_passed_all"] and rep1["baseline"]["rhs_evals"]["max"] == 128000)
check("both retained and rejected candidates", rep1["status_counts"]["keep"] >= 2 and rep1["status_counts"]["discard"] >= 2,
      rep1["status_counts"])
check("rejections name the failed gate", all(r["reason"].startswith(("gates failed", "improvement"))
                                             for r in rep1["candidates"] if r["status"] == "discard"))
check("fresh-seed reproduction passed on seeds 101-103", rep1["reproduction"]["passed"]
      and rep1["reproduction"]["seeds"] == [101, 102, 103])
check("budgets respected", rep1["used"]["iterations"] <= 24 and rep1["used"]["evaluations"] <= 90
      and rep1["used"]["inference_requests"] == 0)
check("evaluator unchanged and ledger checkpoint verified", rep1["pins"]["evaluator_unchanged"]
      and rep1["integrity"]["level"] == "checkpoint-verified" and not rep1["integrity"]["ledger_problems"])
# A missing checkpoint must not be reported as checkpoint-verified.
legacy = b1 / "chain-only"
legacy.mkdir()
shutil.copyfile(b1 / "run" / "ledger.jsonl", legacy / "ledger.jsonl")
legacy_report = pilot["build_report"](legacy, r1)
check("legacy chain-only report remains distinct", legacy_report["integrity"]["level"] == "chain-only"
      and "ledger integrity: chain-only" in pilot["render_md"](legacy_report))
(legacy / "ledger.jsonl").write_text("null\n", encoding="utf-8")
try:
    pilot["build_report"](legacy, r1)
    refused = False
except ledger.LedgerCorrupt:
    refused = True
check("failed ledger refuses report construction", refused)
check("result labelled as an offline fixture, not a capability finding", "not an Athena capability finding" in rep1["result_class"])
check("limitations state RHS-evaluation scope, no wall-clock claim, no global-optimum claim",
      any("not Athena inference acceleration" in x for x in rep1["limitations"])
      and any("not a proven global optimum" in x for x in rep1["limitations"])
      and "not established" in rep1["measured_runtime"]["note"])
check("kept candidates report all scheduled repeats passing; gate rejections do not",
      all(r["gates_passed_all"] for r in rep1["candidates"] if r["status"] == "keep")
      and not any(r["gates_passed_all"] for r in rep1["candidates"] if r["reason"].startswith("gates failed")))
check("uncertainty reported: error spread per candidate and measured runtime separate",
      rep1["best_search"]["max_rel_error"]["n"] == 3 and rep1["measured_runtime"] is not None)
check("promotion is a recommendation only", "recommendation" in rep1["promotion"])
ev_dir = str(r1["evaluator_dir"])
leak = json.dumps(prop1.contexts)
check("proposer context excludes the evaluator, gates, seeds and thresholds",
      ev_dir not in leak and "evaluate.py" not in leak and "1e-05" not in leak
      and all(not ({"gates", "seeds", "evaluator", "spec"} & set(c)) for c in prop1.contexts))
check("proposer sees only config.json", all(set(c["sources"]) == {"config.json"} for c in prop1.contexts))
check("report files written in the run directory", (b1 / "run" / "report.json").exists() and (b1 / "run" / "report.md").exists())

print("== negative control")
b2 = fixture()
s2, rep2 = pilot["run_pilot"](b2 / "fx" / "spec-negative.json", b2 / "run", executor=inproc_executor)
check("negative control: no-improvement, all discarded, no reproduction",
      s2["decision"] == "no-improvement" and rep2["status_counts"]["keep"] == 0 and rep2["reproduction"] is None)
check("negative result stated in the report", rep2["negative_result"] and "baseline stands" in rep2["negative_result"]
      and "Negative result" in (b2 / "run" / "report.md").read_text(encoding="utf-8"))

print("== reproducibility and resume")
b3 = fixture()
s3, rep3 = pilot["run_pilot"](b3 / "fx" / "spec.json", b3 / "run", executor=inproc_executor)
check("independent run: identical deterministic digest",
      rep3["integrity"]["deterministic_digest"] == rep1["integrity"]["deterministic_digest"])
b4 = fixture()
r4 = specmod.load(b4 / "fx" / "spec.json")
dying = Dying((r4["baseline_dir"] / "config.json").read_text(encoding="utf-8"), 2.0, die_at=6)
try:
    pilot["run_pilot"](b4 / "fx" / "spec.json", b4 / "run", executor=inproc_executor, proposer=dying)
    check("simulated kill propagates", False)
except Interrupted:
    check("simulated kill propagates", True)
s4, rep4 = pilot["run_pilot"](b4 / "fx" / "spec.json", b4 / "run", executor=inproc_executor)
check("resumed with a fresh proposer: same decisions as an uninterrupted run",
      rep4["integrity"]["deterministic_digest"] == rep1["integrity"]["deterministic_digest"]
      and s4["decision"] == "promote")
check("resumed ledger checkpoint verifies", rep4["integrity"]["level"] == "checkpoint-verified"
      and ledger.verify_status(b4 / "run" / "ledger.jsonl")["integrity"] == "checkpoint-verified")
check("no writes outside run directories (repository engine and fixtures unchanged)",
      {d: hashing.tree_hash(ROOT / d) for d in repo_before} == repo_before)
check("temporary fixture copies unchanged by the runs",
      all(hashing.tree_hash(b / "fx" / "evaluator") == pos["spec"]["evaluator"]["hash"] for b in (b1, b2, b3, b4)))

# ---------------------------------------------------------------------------------------------------------------
print("== pilot runner through hermeslab.sandbox")
if sys.platform != "win32":
    print("SKIP sandbox section: hermeslab.sandbox is Windows-only")
else:
    run_dir = TMP / "sandbox-run"
    out = subprocess.run([sys.executable, "-B", str(HERE / "Invoke-ExperimentPilot.py"), "--run-dir", str(run_dir)],
                         cwd=ROOT, capture_output=True, text=True, timeout=600)
    rep = json.loads((run_dir / "report.json").read_text(encoding="utf-8")) if (run_dir / "report.json").exists() else {}
    check("runner exits 0 with a promote decision", out.returncode == 0 and rep.get("decision") == "promote",
          out.stdout[-500:] + out.stderr[-500:])
    check("sandboxed run reaches the same decisions as the in-process run",
          rep.get("integrity", {}).get("deterministic_digest") == rep1["integrity"]["deterministic_digest"])
    check("measured evaluator time recorded", rep.get("used", {}).get("evaluator_seconds", 0) > 0)
    again = subprocess.run([sys.executable, "-B", str(HERE / "Invoke-ExperimentPilot.py"), "--run-dir", str(run_dir)],
                           cwd=ROOT, capture_output=True, text=True, timeout=600)
    check("re-running a finished run is a no-op", again.returncode == 0 and json.loads(
        (run_dir / "report.json").read_text(encoding="utf-8"))["integrity"]["records"] == rep["integrity"]["records"])

shutil.rmtree(TMP, ignore_errors=True)
print("ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
