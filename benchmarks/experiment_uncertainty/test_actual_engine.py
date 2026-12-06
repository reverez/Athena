"""Actual E01 ledger-format test on the existing trusted toy-sum fixture."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from hermeslab.experiments import loop, spec as specmod
from ledger_adapter import review_ledger

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "benchmarks" / "experiments" / "toy-sum"

class OneProposal:
    def propose(self, ctx):
        if ctx["iteration"]:
            return None
        return loop.Proposal(description="running total", changes={"solver.py": (
            "def solve(xs, counter):\n"
            "    total = 0\n"
            "    for x in xs:\n"
            "        counter.tick()\n"
            "        total += x\n"
            "    return total\n"
        )}, inference_requests=0)

def fixture_executor(command, cwd, timeout_s, memory_mib, max_processes, log_path):
    # Bounded executor for known fixture code, NOT a security boundary.
    with Path(log_path).open("wb") as log:
        try:
            proc = subprocess.run(command, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                  timeout=min(20, timeout_s), check=False)
        except subprocess.TimeoutExpired:
            return {"returncode": None, "timed_out": True, "seconds": None}
    return {"returncode": proc.returncode, "timed_out": False, "seconds": 0.0}

class TestActualEngine(unittest.TestCase):
    def test_completed_reproduction(self):
        with tempfile.TemporaryDirectory(prefix="athena-pair-test-") as tmp:
            base = Path(tmp)
            shutil.copytree(FIXTURE, base / "fixture", ignore=shutil.ignore_patterns("__pycache__"))
            resolved = specmod.load(base / "fixture" / "spec.json")
            summary = loop.run(resolved, base / "run", OneProposal(), executor=fixture_executor)
            self.assertEqual(summary["inference_requests"], 0)
            self.assertEqual(summary["decision"], "promote")  # fixture recommendation only
            path = Path(summary["ledger"])
            raw = path.read_bytes()
            result = review_ledger(raw, hashlib.sha256(raw).hexdigest(),
                                   resolved["spec_hash"], "ops", deterministic=True)
            a = result["analysis"]
            self.assertEqual(a["valid_pairs"], 3)
            self.assertEqual(a["scheduled_pairs"], 3)
            self.assertEqual(a["median_difference"], 1770)
            self.assertEqual(a["status"], "deterministic_observations_only")
            self.assertIsNone(a["interval"])
            self.assertEqual(result["candidate"], summary["best"])
            self.assertEqual(path.read_bytes(), raw)

if __name__ == "__main__":
    unittest.main()
