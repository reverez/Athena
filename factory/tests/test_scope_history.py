"""Read-only recovery history checks using actual temporary receipt files."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from factory.scope_audit import ScopeError, manifest_digest
from factory.scope_receipts import begin, finish, identity, paths
from factory.scope_history import check_history


def h(s):
    return hashlib.sha256(s.encode()).hexdigest()


class HistoryTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.task = "task-1"
        self.initial = {"src/a.py": h("a"), "src/b.py": h("b")}
        self.middle = {**self.initial, "src/a.py": h("a-new")}
        self.final = {**self.middle, "src/b.py": h("b-new")}
        self.expected = []

    def record(self, step, attempt, before, after, allowed, outcome="completed"):
        key = {"task_id": self.task, "step_id": step, "attempt": attempt}
        start = begin(self.root, **key, allowed_files=allowed, before=before)
        end = finish(self.root, **key, start_sha256=start, after=after, outcome=outcome)
        self.expected.append({"step_id": step, "attempt": attempt,
                              "start_sha256": start, "finish_sha256": end})

    def two_steps(self):
        self.record("t001", 1, self.initial, self.middle, ["src/a.py"])
        self.record("t002", 1, self.middle, self.final, ["src/b.py"])

    def check(self, current=None, expected=None, initial=None):
        return check_history(self.root, task_id=self.task,
                             expected=self.expected if expected is None else expected,
                             initial_sha256=manifest_digest(self.initial) if initial is None else initial,
                             current=self.final if current is None else current)

    def test_complete_two_step_history(self):
        self.two_steps()
        result = self.check()
        self.assertEqual(result["status"], "history_consistent_review_required")
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(result["candidate_sha256"], manifest_digest(self.final))
        self.assertFalse(result["resume_authorized"])
        self.assertFalse(result["retry_authorized"])
        self.assertFalse(result["delivery_authorized"])

    def test_empty_history_requires_matching_baseline(self):
        self.assertEqual(self.check(self.initial)["attempts"], 0)
        with self.assertRaisesRegex(ScopeError, "current inventory"):
            self.check()

    def test_missing_receipt_or_unknown_attempt(self):
        self.two_steps()
        with self.assertRaisesRegex(ScopeError, "missing or unexpected"):
            self.check(expected=self.expected[:1])
        _, end = paths(self.root, identity(self.task, "t002", 1))
        end.unlink()
        with self.assertRaisesRegex(ScopeError, "missing or unexpected"):
            self.check()

    def test_unfinished_attempt_and_foreign_file(self):
        self.record("t001", 1, self.initial, self.middle, ["src/a.py"])
        start = begin(self.root, task_id=self.task, step_id="t002", attempt=1,
                      allowed_files=["src/b.py"], before=self.middle)
        with self.assertRaisesRegex(ScopeError, "missing or unexpected"):
            self.check(self.middle)
        self.expected.append({"step_id": "t002", "attempt": 1,
                              "start_sha256": start, "finish_sha256": None})
        with self.assertRaisesRegex(ScopeError, "unfinished attempt"):
            self.check(self.middle)

    def test_baseline_discontinuity(self):
        self.record("t001", 1, self.initial, self.middle, ["src/a.py"])
        self.record("t002", 1, self.initial, self.final, ["src/a.py", "src/b.py"])
        with self.assertRaisesRegex(ScopeError, "discontinuity"):
            self.check()

    def test_stale_current_or_initial_digest(self):
        self.two_steps()
        with self.assertRaisesRegex(ScopeError, "current inventory"):
            self.check(self.middle)
        with self.assertRaisesRegex(ScopeError, "discontinuity"):
            self.check(initial="0" * 64)

    def test_cancelled_history(self):
        self.record("t001", 1, self.initial, self.middle, ["src/a.py"], "cancelled")
        with self.assertRaisesRegex(ScopeError, "operator review"):
            self.check(self.middle)

    def test_out_of_scope_history(self):
        self.record("t001", 1, self.initial, self.final, ["src/a.py"])
        with self.assertRaisesRegex(ScopeError, "operator review"):
            self.check()

    def test_sequence_gap_and_reordering(self):
        self.two_steps()
        with self.assertRaisesRegex(ScopeError, "discontinuity"):
            self.check(expected=list(reversed(self.expected)))
        self.expected[0]["attempt"] = 2
        with self.assertRaisesRegex(ScopeError, "sequence gap"):
            self.check()

    def test_hard_link_receipt_refused(self):
        import os
        self.two_steps()
        start, _ = paths(self.root, identity(self.task, "t001", 1))
        try:
            os.link(start, self.root / "alias.json")
        except OSError as exc:
            self.skipTest("hard link creation unavailable: " + str(exc))
        with self.assertRaisesRegex(ScopeError, "unsupported receipt object"):
            self.check()

    def test_unexpected_directory_or_tampered_bytes(self):
        self.two_steps()
        extra = self.root / "foreign"
        extra.mkdir()
        with self.assertRaisesRegex(ScopeError, "unsupported receipt object"):
            self.check()
        extra.rmdir()
        start, _ = paths(self.root, identity(self.task, "t001", 1))
        start.write_bytes(start.read_bytes() + b" ")
        with self.assertRaisesRegex(ScopeError, "differ from pin"):
            self.check()


if __name__ == "__main__":
    unittest.main()
