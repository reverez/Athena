import hashlib
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from adapter import assemble, check_runtime_digest, derive_result
from contract import Refusal, snapshot
from test_contract import fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hermeslab import context, tasks as runtime_tasks


def observations():
    base, subtasks, results = fixture()
    rows = [(task.id, base | result.changes, result.outcome, result.elapsed_ms)
            for task, result in zip(subtasks, results)]
    return base, subtasks, rows


class AdapterTests(unittest.TestCase):
    def test_observed_changes_and_merge(self):
        base, subtasks, rows = observations()
        candidate, pin = assemble("parent", base, subtasks, rows, budget_ms=500)
        self.assertEqual(pin, snapshot(candidate))
        self.assertEqual(candidate["parser.py"], rows[0][1]["parser.py"])
        self.assertEqual(candidate["report.py"], rows[1][1]["report.py"])
        self.assertEqual(base, fixture()[0])

    def test_outside_scope_and_missing_unchanged_file(self):
        base, subtasks, rows = observations()
        for observed in (rows[0][1] | {"unexpected.py": b"x"},
                         {"parser.py": rows[0][1]["parser.py"]},
                         rows[0][1] | {"report.py": b"changed"}):
            with self.subTest(observed=observed), self.assertRaises(Refusal):
                derive_result(base, observed, subtasks[0], outcome="completed", elapsed_ms=200)

    def test_explicit_deletion_and_addition(self):
        base, subtasks, _ = observations()
        task = replace(subtasks[0], writable=("parser.py", "new.py"))
        observed = {"report.py": base["report.py"], "new.py": b"x"}
        result = derive_result(base, observed, task, outcome="completed", elapsed_ms=100)
        self.assertEqual(result.changes, {"new.py": b"x", "parser.py": None})

    def test_noop_stale_out_of_order_and_failed(self):
        base, subtasks, rows = observations()
        with self.assertRaises(Refusal):
            derive_result(base, base, subtasks[0], outcome="completed", elapsed_ms=200)
        with self.assertRaises(Refusal):
            derive_result(base | {"parser.py": b"newer"}, rows[0][1], subtasks[0],
                          outcome="completed", elapsed_ms=200)
        for bad in (list(reversed(rows)), rows[:-1],
                    [(rows[0][0], rows[0][1], "failed", 200), rows[1]]):
            with self.assertRaises(Refusal):
                assemble("parent", base, subtasks, bad, budget_ms=1000)
        with self.assertRaises(Refusal):
            assemble("parent", base, subtasks, rows, budget_ms=499)

    def test_existing_runtime_digest_bridge(self):
        base, subtasks, rows = observations()
        candidate, pin = assemble("parent", base, subtasks, rows, budget_ms=500)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for p, value in candidate.items():
                (root / p).write_bytes(value)
            def observe():
                observed = {p.relative_to(root).as_posix(): p.read_bytes()
                            for p in context.files(root)}
                return observed, runtime_tasks.candidate_digest(root)
            runtime_pin = runtime_tasks.candidate_digest(root)
            evaluator = hashlib.sha256(b"trusted synthetic verifier").hexdigest()
            result = {"sha256": evaluator, "candidate_sha256": runtime_pin, "all_passed": True}
            review = check_runtime_digest(candidate, read_runtime_snapshot=observe,
                verifier_result=result, pinned_evaluator=evaluator)
            self.assertEqual(review["prototype_sha256"], pin)
            self.assertEqual(review["runtime_candidate_sha256"], runtime_pin)
            self.assertEqual(review["status"], "review_required")
            (root / "report.py").write_bytes(b"drift")
            result["candidate_sha256"] = runtime_tasks.candidate_digest(root)
            with self.assertRaises(Refusal):
                check_runtime_digest(candidate, read_runtime_snapshot=observe,
                    verifier_result=result, pinned_evaluator=evaluator)

    def test_declared_verdict_and_inventory_refusals(self):
        base, subtasks, rows = observations()
        candidate, pin = assemble("parent", base, subtasks, rows, budget_ms=500)
        evaluator = "a" * 64
        result = {"sha256": evaluator, "candidate_sha256": pin, "all_passed": True}
        for changes in ({"all_passed": 1}, {"all_passed": False},
                        {"candidate_sha256": "b" * 64}, {"sha256": "b" * 64}):
            with self.assertRaises(Refusal):
                check_runtime_digest(candidate, read_runtime_snapshot=lambda: (candidate, pin),
                                     verifier_result=result | changes, pinned_evaluator=evaluator)
        with self.assertRaises(Refusal):
            check_runtime_digest(candidate,
                read_runtime_snapshot=lambda: (candidate | {"extra.py": b"x"}, pin), verifier_result=result, pinned_evaluator=evaluator)
        pins = iter([pin, "b" * 64])
        with self.assertRaises(Refusal):
            check_runtime_digest(candidate, read_runtime_snapshot=lambda: (candidate, next(pins)),
                                 verifier_result=result, pinned_evaluator=evaluator)


if __name__ == "__main__":
    unittest.main()
