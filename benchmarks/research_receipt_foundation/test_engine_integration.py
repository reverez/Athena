"""Integration against real E01 loop output using only the existing trusted toy fixture."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from bridge import BindingError, bind_baseline_metric, ledger
from hermeslab.experiments import loop, spec as specmod

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "benchmarks" / "experiments" / "toy-sum"


class OneTrustedProposal:
    """A fixed reviewed fixture change; never launches a model."""
    def propose(self, ctx):
        if ctx["iteration"] != 0:
            return None
        return loop.Proposal(description="fixture running total", changes={"solver.py": (
            "def solve(xs, counter):\n"
            "    total = 0\n"
            "    for x in xs:\n"
            "        counter.tick()\n"
            "        total += x\n"
            "    return total\n"
        )}, inference_requests=0)


def fixture_executor(command, cwd, timeout_s, memory_mib, max_processes, log_path):
    """Bounded subprocess for known fixture code only; NOT filesystem isolation."""
    with Path(log_path).open("wb") as log:
        try:
            proc = subprocess.run(command, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                  timeout=min(20, timeout_s), check=False)
        except subprocess.TimeoutExpired:
            return {"returncode": None, "timed_out": True, "seconds": None}
    return {"returncode": proc.returncode, "timed_out": False, "seconds": 0.0}


class EngineIntegrationTests(unittest.TestCase):
    def test_actual_ledger_and_raw_results(self):
        with tempfile.TemporaryDirectory(prefix="research-e01-contract-") as temp:
            base = Path(temp)
            shutil.copytree(FIXTURE, base / "fixture", ignore=shutil.ignore_patterns("__pycache__"))
            resolved = specmod.load(base / "fixture" / "spec.json")
            run_dir = base / "run"
            summary = loop.run(resolved, run_dir, OneTrustedProposal(), executor=fixture_executor)
            self.assertEqual(summary["inference_requests"], 0)
            self.assertEqual(summary["decision"], "promote")  # fixture recommendation only
            path = Path(summary["ledger"])
            self.assertEqual(ledger.verify(path), [])
            raw = path.read_bytes()
            rows = [json.loads(line) for line in raw.splitlines()]
            header = rows[0]
            anchor = {"ledger_sha256": hashlib.sha256(raw).hexdigest(),
                      "final_hash": rows[-1]["hash"], "record_count": len(rows),
                      "experiment_id": header["experiment"], "run_id": "fixture-run",
                      "spec_hash": resolved["spec_hash"],
                      "evaluator_pin": resolved["spec"]["evaluator"]["hash"]}
            baseline = next(row for row in rows if row["kind"] == "baseline")
            self.assertEqual(len(baseline["repeats"]), 3)
            for rep in baseline["repeats"]:
                with self.subTest(seed=rep["seed"]):
                    obs = bind_baseline_metric(raw, anchor=anchor, evaluation=rep["evaluation"],
                                               metric="ops", unit="count", observation_id="o1")
                    self.assertEqual(obs["observation"]["value"], 1830)
                    self.assertEqual(obs["observation"]["seed"], rep["seed"])
                    self.assertEqual(obs["binding"]["result_record_hash"], baseline["hash"])
                    self.assertEqual(obs["binding"]["status"], "ledger_bound_review_required")
                    # Receipt names come from the trusted fixture contract, not arbitrary ledger paths.
                    result_path = run_dir / "evals" / (
                        f"e{rep['evaluation']:06d}-baseline-s{rep['seed']}.result.json")
                    result = json.loads(result_path.read_text(encoding="utf-8"))
                    self.assertEqual(result["metrics"], rep["metrics"])
                    self.assertIn("raw evaluator result and execution authenticity", obs["unresolved"])
            candidate_eval = next(row for row in rows if row["kind"] == "evaluation-start"
                                  and row["label"] != "baseline")
            with self.assertRaises(BindingError):
                bind_baseline_metric(raw, anchor=anchor, evaluation=candidate_eval["evaluation"],
                                     metric="ops", unit="count", observation_id="o2")
            with self.assertRaises(BindingError):
                bind_baseline_metric(raw, anchor=anchor, evaluation=1, metric="not-a-metric",
                                     unit="count", observation_id="o3")
            self.assertEqual(path.read_bytes(), raw)  # bridge never repairs/writes the ledger


if __name__ == "__main__":
    unittest.main()
