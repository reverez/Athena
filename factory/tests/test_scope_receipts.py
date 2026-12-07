"""Actual temporary receipt files, trusted synthetic inventories, no agent calls."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from factory.scope_audit import ScopeError
from factory.scope_receipts import begin, finish, review, paths, identity, digest, encode


def h(s):
    return hashlib.sha256(s.encode()).hexdigest()


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.key = {"task_id": "task-1", "step_id": "t001", "attempt": 1}
        self.before = {"src/app.py": h("old"), "tests/test_app.py": h("test")}
        self.after = {**self.before, "src/app.py": h("new")}
        self.start, self.end = paths(self.root, identity(**self.key))

    def start_attempt(self):
        return begin(self.root, **self.key, allowed_files=["src/app.py"], before=self.before)

    def finish_attempt(self, pin, after=None, outcome="completed"):
        return finish(self.root, **self.key, start_sha256=pin,
                      after=self.after if after is None else after, outcome=outcome)

    def check(self, start, end, current=None):
        return review(self.root, **self.key, start_sha256=start, finish_sha256=end,
                      current=self.after if current is None else current)

    def test_round_trip_and_external_pins(self):
        start = self.start_attempt()
        end = self.finish_attempt(start)
        result = self.check(start, end)
        self.assertEqual(start, digest(self.start.read_bytes()))
        self.assertEqual(end, digest(self.end.read_bytes()))
        self.assertEqual(result["status"], "eligible_for_independent_verification")
        self.assertFalse(result["retry_authorized"])
        self.assertFalse(result["delivery_authorized"])

    def test_scope_violation_requires_review(self):
        start = self.start_attempt()
        after = {**self.after, "tests/test_app.py": h("changed")}
        end = self.finish_attempt(start, after)
        result = self.check(start, end, after)
        self.assertEqual(result["status"], "needs-review")
        self.assertEqual(result["violations"], ["tests/test_app.py"])

    def test_failed_cancelled_interrupted_do_not_become_eligible(self):
        for attempt, outcome in enumerate(("failed", "cancelled", "interrupted"), 2):
            key = {**self.key, "attempt": attempt}
            start = begin(self.root, **key, allowed_files=["src/app.py"], before=self.before)
            end = finish(self.root, **key, start_sha256=start, after=self.after, outcome=outcome)
            result = review(self.root, **key, start_sha256=start, finish_sha256=end, current=self.after)
            self.assertEqual(result["status"], "needs-review")
            self.assertFalse(result["retry_authorized"])

    def test_missing_or_partial_receipt_blocks_resume(self):
        start = self.start_attempt()
        with self.assertRaises(ScopeError):
            self.check(start, "0" * 64)
        self.end.write_bytes(b'{"schema":')
        with self.assertRaises(ScopeError):
            self.check(start, digest(self.end.read_bytes()))
        with self.assertRaises(ScopeError):
            self.finish_attempt(start)
        self.assertEqual(self.end.read_bytes(), b'{"schema":')

    def test_no_overwrite_or_rebaseline(self):
        start = self.start_attempt()
        saved = self.start.read_bytes()
        with self.assertRaises(ScopeError):
            self.start_attempt()
        self.assertEqual(self.start.read_bytes(), saved)
        end = self.finish_attempt(start)
        saved = self.end.read_bytes()
        with self.assertRaises(ScopeError):
            self.finish_attempt(start)
        self.assertEqual(self.end.read_bytes(), saved)
        self.assertEqual(self.check(start, end)["outcome"], "completed")

    def test_reject_stale_current_inventory_and_wrong_identity(self):
        start = self.start_attempt()
        end = self.finish_attempt(start)
        with self.assertRaisesRegex(ScopeError, "current inventory"):
            self.check(start, end, self.before)
        with self.assertRaises(ScopeError):
            review(self.root, **{**self.key, "attempt": 2}, start_sha256=start,
                   finish_sha256=end, current=self.after)

    def test_tampered_receipts_and_forged_audit(self):
        start = self.start_attempt()
        end = self.finish_attempt(start)
        value = json.loads(self.end.read_bytes())
        value["audit"]["status"] = "forged"
        raw = encode(value)
        self.end.write_bytes(raw)
        with self.assertRaisesRegex(ScopeError, "differ from pin"):
            self.check(start, end)
        with self.assertRaisesRegex(ScopeError, "audit mismatch"):
            self.check(start, digest(raw))

    def test_invalid_start_never_writes_receipt(self):
        for allowed in ([], ["../outside"], ["src/*"]):
            with self.assertRaises(ScopeError):
                begin(self.root, **self.key, allowed_files=allowed, before=self.before)
            self.assertFalse(self.start.exists())
        with self.assertRaises(ScopeError):
            begin(self.root, **{**self.key, "step_id": "../escape"},
                  allowed_files=["src/app.py"], before=self.before)

    def test_missing_or_inconsistent_pin_refused(self):
        start = self.start_attempt()
        for wrong in (None, "", "0" * 64):
            with self.assertRaises(ScopeError):
                self.finish_attempt(wrong)
        self.assertFalse(self.end.exists())
        end = self.finish_attempt(start)
        with self.assertRaises(ScopeError):
            self.check(start, None)

    def test_bad_finish_does_not_create_receipt(self):
        start = self.start_attempt()
        with self.assertRaises(ScopeError):
            self.finish_attempt(start, outcome="unknown")
        with self.assertRaises(ScopeError):
            self.finish_attempt(start, after={"../bad": h("bad")})
        self.assertFalse(self.end.exists())


if __name__ == "__main__":
    unittest.main()
