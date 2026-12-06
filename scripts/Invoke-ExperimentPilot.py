"""Run the offline #24 experiment pilot (ODE integrator cost) and write a report from its ledger.

    python -B scripts/Invoke-ExperimentPilot.py --run-dir DIR [--spec PATH] [--negative]

No model, no inference, no network, no lease: the proposer is the conventional optimizer in
benchmarks/experiments/ode-pilot/optimizer.py and every evaluation runs the pinned evaluator through the runtime's
bounded Windows job object (hermeslab.sandbox). Re-running with the same --run-dir resumes the ledger.

Everything is written inside --run-dir: ledger.jsonl, results.tsv, evals/, candidates/, report.json and report.md.
A 'promote' decision is a recommendation in that ledger only. Nothing is applied to any source tree or to the
operational runtime.

Exit codes: 0 finished (any decision, including a negative result), 1 refused or failed (bad pins, ledger
problems, engine error), 2 usage.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "benchmarks" / "experiments" / "ode-pilot"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PILOT))

from hermeslab.experiments import hashing, ledger, loop, spec as specmod  # noqa: E402
import optimizer  # noqa: E402

RESULT_CLASS = ("offline fixture: synthetic benchmark problem with deterministic cost; timings and memory are "
                "measured on this machine only and are not an Athena capability finding")
MEASURED = ("sim_ms", "peak_wset_mib")  # machine-dependent metrics: reported, never decided on


def _spread(values):
    vals = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if not vals:
        return None
    return {"n": len(vals), "min": min(vals), "median": statistics.median(vals), "max": max(vals)}


def _repeats_summary(repeats, scheduled):
    """Spread of each metric over the successful repeats. ``gates_passed_all`` is true only when every one of the
    ``scheduled`` repeats ran, succeeded and passed its gates: a crash, a missing repeat or a gate failure on any
    repeat makes it false, even if the remaining repeats passed."""
    ok = [r for r in repeats if r.get("status") == "ok"]
    m = [r["metrics"] for r in ok]
    return {"repeats": len(repeats), "ok": len(ok), "seeds": [r.get("seed") for r in repeats],
            "rhs_evals": _spread([x.get("rhs_evals") for x in m]),
            "max_rel_error": _spread([x.get("max_rel_error") for x in m]),
            "sim_ms": _spread([x.get("sim_ms") for x in m]),
            "peak_wset_mib": _spread([x.get("peak_wset_mib") for x in m]),
            "evaluator_seconds": round(sum((r.get("timing") or {}).get("seconds") or 0 for r in repeats), 3),
            "config": ({"method": m[0].get("method"), "steps": m[0].get("steps")} if m else None),
            "scheduled": scheduled,
            "gates_passed_all": (scheduled > 0 and len(repeats) == scheduled
                                 and all(r.get("status") == "ok" and r.get("gates_passed") is True for r in repeats))}


def deterministic_digest(records):
    """Digest of every decision and deterministic metric. Excludes wall-clock data and measured metrics, which
    the engine's own decision digest includes (so that one differs between otherwise identical runs)."""
    rows = []
    for r in records:
        if r["kind"] not in ("baseline", "candidate", "reproduction", "stop", "final"):
            continue
        row = {k: r.get(k) for k in ("kind", "candidate", "parent", "status", "reason", "stat", "improvement_pct",
                                      "decision", "stop_reason", "best", "passed", "changes_hash", "tree_hash")}
        for key in ("repeats", "baseline_repeats"):
            row[key] = [{"seed": x.get("seed"), "status": x.get("status"),
                         "metrics": {k: v for k, v in (x.get("metrics") or {}).items() if k not in MEASURED}}
                        for x in r.get(key) or []]
        rows.append(row)
    return hashing.json_hash(rows)


def build_report(run_dir, resolved):
    run_dir = Path(run_dir)
    path = run_dir / "ledger.jsonl"
    status = ledger.verify_status(path)
    problems = status["problems"]
    if status["integrity"] == "failed":
        raise ledger.LedgerCorrupt("; ".join(problems))
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    spec = resolved["spec"]
    header = records[0]
    final = next((r for r in records if r["kind"] == "final"), None)
    base = next((r for r in records if r["kind"] == "baseline"), None)
    repro = next((r for r in records if r["kind"] == "reproduction"), None)
    cands = [r for r in records if r["kind"] == "candidate"]
    n_search, n_repro = len(spec["seeds"]["search"]), len(spec["seeds"]["reproduction"])
    base_sum = _repeats_summary(base["repeats"], n_search) if base else None
    rows = []
    for c in cands:
        s = _repeats_summary(c.get("repeats") or [], n_search)
        rows.append({"candidate": c["candidate"], "parent": c.get("parent"), "proposal": c.get("description"),
                     "status": c["status"], "reason": c.get("reason"), "stat": c.get("stat"),
                     "improvement_pct": c.get("improvement_pct"), **s})
    best = final["best"] if final else None
    best_row = next((r for r in rows if r["candidate"] == best), None)
    evaluations = sum(r["kind"] == "evaluation-start" for r in records)
    decision = final["decision"] if final else "incomplete"
    measured = None
    if base_sum and best_row and base_sum["sim_ms"] and best_row["sim_ms"]:
        measured = {"baseline_sim_ms_median": base_sum["sim_ms"]["median"],
                    "best_sim_ms_median": best_row["sim_ms"]["median"],
                    "speedup_median_ratio": round(base_sum["sim_ms"]["median"] / max(best_row["sim_ms"]["median"],
                                                                                    1e-9), 2),
                    "note": ("measured wall time of the integration only; machine-dependent, 3 repeats, no "
                             "confidence interval: a wall-clock improvement is not established")}
    negative = None
    if decision == "no-improvement":
        negative = ("No candidate passed the gates with at least the required improvement; the baseline stands. "
                    f"{len(cands)} candidates tried, {sum(r['status'] == 'discard' for r in rows)} discarded.")
    elif decision == "not-reproduced":
        negative = "The best search-seed candidate did not reproduce on fresh seeds; nothing is recommended."
    report = {
        "schema": "athena.experiment-pilot-report/1", "result_class": RESULT_CLASS,
        "experiment": spec["id"], "question": spec["question"], "hypothesis": spec["hypothesis"],
        "engine_version": header.get("engine_version"), "spec_hash": header.get("spec_hash"),
        "pins": {"baseline": spec["baseline"]["hash"], "evaluator": spec["evaluator"]["hash"],
                 "evaluator_final": final.get("evaluator_hash_final") if final else None,
                 "evaluator_unchanged": final.get("evaluator_unchanged") if final else None},
        "seeds": spec["seeds"], "gates": spec["gates"],
        "proposer": "optimizer.BisectionProposer (geometric descent + bisection; deterministic; 0 inference requests)",
        "budget": spec["budget"],
        "used": {"iterations": len(cands), "evaluations": evaluations,
                 "wall_s": max((r.get("timing") or {}).get("wall_s_used", 0) for r in records),
                 "inference_requests": final.get("inference_requests") if final else None,
                 "evaluator_seconds": round(sum(r["evaluator_seconds"] for r in rows)
                                            + (base_sum["evaluator_seconds"] if base_sum else 0), 3)},
        "decision": decision, "stop_reason": final.get("stop_reason") if final else None,
        "best": best, "best_config": best_row["config"] if best_row else (base_sum or {}).get("config"),
        "baseline": base_sum, "best_search": best_row,
        "reproduction": None if not repro else {
            "passed": repro.get("passed"), "reason": repro.get("reason"), "seeds": repro.get("seeds"),
            "baseline": _repeats_summary(repro.get("baseline_repeats") or [], n_repro),
            "candidate": _repeats_summary(repro.get("repeats") or [], n_repro),
            "improvement_pct": repro.get("improvement_pct")},
        "measured_runtime": measured, "negative_result": negative,
        "candidates": rows,
        "status_counts": {s: sum(r["status"] == s for r in rows) for s in ("keep", "discard", "crash", "invalid")},
        "integrity": {"level": status["integrity"], "ledger_problems": problems, "records": len(records),
                      "engine_decision_digest": ledger.decision_digest(records),
                      "deterministic_digest": deterministic_digest(records)},
        "promotion": "recommendation recorded in the ledger only; nothing applied outside the run directory",
        "limitations": [
            "Synthetic problem; demonstrates the workflow, not a performance claim about Athena.",
            "The cost reduction is in right-hand-side evaluations of this fixture. It is not Athena inference "
            "acceleration and not a proven wall-clock improvement.",
            "The best configuration is the cheapest the monotone search found to a 5 % step ratio on the search "
            "seeds, not a proven global optimum; it sits close to the error gate on those seeds.",
            "Search assumes the error falls monotonically with the step count.",
            "The evaluator process has the user's filesystem permissions (job object bounds resources only); "
            "the post-run evaluator and candidate hash checks detect, not prevent, tampering.",
            "Statistical uncertainty: rhs_evals is deterministic; max_rel_error spread is over 3 seeds x 8 "
            "trajectories; runtime has 3 repeats with no confidence interval.",
        ],
    }
    return report


def render_md(rep):
    def fmt(v):
        return "" if v is None else (f"{v:.3g}" if isinstance(v, float) else str(v))
    lines = [f"# Experiment pilot report: {rep['experiment']}", "", f"> {rep['result_class']}", "",
             f"**Decision:** {rep['decision']} (stop: {rep['stop_reason']}). **Best:** {rep['best']} "
             f"{rep['best_config']}", "", f"Question: {rep['question']}", "", f"Hypothesis: {rep['hypothesis']}", ""]
    if rep["negative_result"]:
        lines += [f"**Negative result:** {rep['negative_result']}", ""]
    b, u = rep["budget"], rep["used"]
    lines += ["| Budget | Limit | Used |", "|---|---|---|",
              f"| iterations | {b['iterations']} | {u['iterations']} |",
              f"| evaluations | {b['evaluations']} | {u['evaluations']} |",
              f"| wall s | {b['wall_s']} | {fmt(u['wall_s'])} |",
              f"| inference requests | {b['inference_requests']} | {u['inference_requests']} |", ""]
    lines += ["| Candidate | Proposal | Status | rhs_evals | max_rel_error (min/median/max) | sim ms median | Reason |",
              "|---|---|---|---|---|---|---|"]
    for r in rep["candidates"]:
        e = r["max_rel_error"] or {}
        lines.append(f"| {r['candidate']} | {r['proposal']} | {r['status']} | {fmt(r['stat'])} | "
                     f"{fmt(e.get('min'))} / {fmt(e.get('median'))} / {fmt(e.get('max'))} | "
                     f"{fmt((r['sim_ms'] or {}).get('median'))} | {r['reason']} |")
    rp = rep["reproduction"]
    lines += ["", "## Fresh-seed reproduction", ""]
    if rp:
        lines += [f"Seeds {rp['seeds']}: passed={rp['passed']} ({rp['reason']}); improvement "
                  f"{fmt(rp['improvement_pct'])}%. Candidate max_rel_error max "
                  f"{fmt((rp['candidate']['max_rel_error'] or {}).get('max'))}."]
    else:
        lines += ["Not run (no candidate was kept, or the run aborted)."]
    if rep["measured_runtime"]:
        m = rep["measured_runtime"]
        lines += ["", f"Measured integration time: baseline {fmt(m['baseline_sim_ms_median'])} ms, best "
                      f"{fmt(m['best_sim_ms_median'])} ms (x{m['speedup_median_ratio']}; {m['note']})."]
    i = rep["integrity"]
    lines += ["", "## Integrity", "", f"- evaluator pin {rep['pins']['evaluator']}, unchanged: "
              f"{rep['pins']['evaluator_unchanged']}", f"- ledger integrity: {i['level']}",
              f"- ledger records {i['records']}, problems: "
              f"{i['ledger_problems'] or 'none'}", f"- deterministic digest {i['deterministic_digest']}",
              f"- promotion: {rep['promotion']}", "", "## Limitations", ""] + [f"- {x}" for x in rep["limitations"]]
    return "\n".join(lines) + "\n"


def run_pilot(spec_path, run_dir, executor=None, proposer=None, clock=None):
    resolved = specmod.load(spec_path)
    for key, d in (("baseline", resolved["baseline_dir"]), ("evaluator", resolved["evaluator_dir"])):
        if hashing.tree_hash(d) != resolved["spec"][key]["hash"]:
            raise SystemExit(f"refused: {key} tree does not match its pin")
    if proposer is None:
        base_cfg = (resolved["baseline_dir"] / "config.json").read_text(encoding="utf-8")
        proposer = optimizer.BisectionProposer(base_cfg, resolved["spec"]["acceptance"]["min_improvement_pct"])
    kw = {"clock": clock} if clock else {}
    summary = loop.run(resolved, run_dir, proposer, executor=executor, **kw)
    report = build_report(run_dir, resolved)
    Path(run_dir, "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    Path(run_dir, "report.md").write_text(render_md(report), encoding="utf-8")
    return summary, report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", required=True, help="new or resumable run directory (outside the fixture)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--spec", default=str(PILOT / "spec.json"))
    g.add_argument("--negative", action="store_true", help="run the negative-control spec")
    a = ap.parse_args(argv)
    spec_path = PILOT / "spec-negative.json" if a.negative else Path(a.spec)
    try:
        _, rep = run_pilot(spec_path, Path(a.run_dir))
    except (specmod.SpecError, loop.ResumeMismatch, loop.RunDirError, ledger.LedgerCorrupt) as e:
        print(f"refused: {e}")
        return 1
    print(json.dumps({k: rep[k] for k in ("experiment", "decision", "stop_reason", "best", "best_config", "used",
                                          "negative_result")}, indent=1))
    print(f"report: {Path(a.run_dir) / 'report.md'}")
    return 0 if rep["integrity"]["level"] == "checkpoint-verified" else 1


if __name__ == "__main__":
    sys.exit(main())
