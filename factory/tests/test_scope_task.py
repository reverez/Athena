"""Read-only task-state bridge tests, using actual temporary receipt files."""
from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest

from factory.scope_audit import ScopeError, manifest_digest
from factory.scope_receipts import begin, finish
from factory.scope_task import review_task


def h(s):
    return hashlib.sha256(s.encode()).hexdigest()


class TaskScopeTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.initial = {"src/a.py": h("a"), "src/b.py": h("b")}
        self.current = {**self.initial, "src/a.py": h("new")}
        self.approved = [{"id": "t001", "allowed_files": ["src/a.py"]},
                         {"id": "t002", "allowed_files": ["src/b.py"]}]
        self.task = {"id": "task-1", "mode": "supervised", "status": "interrupted",
                     "approved_gates": ["decomposition"], "steps": [
            {"id": "inspect", "kind": "inspect", "status": "done", "attempts": 1, "depends_on": []},
            {"id": "t001", "kind": "agent", "status": "done", "attempts": 1,
             "depends_on": ["inspect"], "from_decompose": True, "allowed_files": ["src/a.py"]},
            {"id": "t002", "kind": "agent", "status": "pending", "attempts": 0,
             "depends_on": ["t001"], "from_decompose": True, "allowed_files": ["src/b.py"]},
            {"id": "verify", "kind": "verify", "status": "pending", "attempts": 0, "depends_on": ["t002"]},
            {"id": "deliver", "kind": "deliver", "status": "pending", "attempts": 0, "depends_on": ["verify"]},
        ]}
        self.expected = [self.record(["src/a.py"])]

    def record(self, scope):
        key = {"task_id": "task-1", "step_id": "t001", "attempt": 1}
        start = begin(self.root, **key, allowed_files=scope, before=self.initial)
        end = finish(self.root, **key, start_sha256=start, after=self.current, outcome="completed")
        return {"step_id": "t001", "attempt": 1, "start_sha256": start, "finish_sha256": end}

    def check(self, **overrides):
        kwargs = {"approved_task_id": "task-1", "approved_steps": self.approved,
                  "expected": self.expected, "initial_sha256": manifest_digest(self.initial),
                  "current": self.current}
        kwargs.update(overrides)
        return review_task(self.task, self.root, **kwargs)

    def test_settled_prefix_and_no_state_mutation(self):
        original = deepcopy(self.task)
        result = self.check()
        self.assertEqual(result["settled_scoped_steps"], ["t001"])
        self.assertEqual(result["pending_scoped_steps"], ["t002"])
        self.assertFalse(result["resume_authorized"])
        self.assertFalse(result["task_state_authorized"])
        self.assertEqual(original, self.task)

    def test_pending_attempt_refused(self):
        self.task["steps"][2]["attempts"] = 1
        with self.assertRaisesRegex(ScopeError, "historical attempts"):
            self.check()

    def test_running_or_failed_step_refused(self):
        for status in ("running", "failed", "skipped"):
            self.task["steps"][2]["status"] = status
            with self.subTest(status=status), self.assertRaisesRegex(ScopeError, "requires review"):
                self.check()

    def test_repeated_completed_attempt_refused(self):
        self.task["steps"][1]["attempts"] = 2
        with self.assertRaisesRegex(ScopeError, "repeated agent"):
            self.check()

    def test_task_scope_drift(self):
        self.task["steps"][1]["allowed_files"].append("src/b.py")
        with self.assertRaisesRegex(ScopeError, "scope differs"):
            self.check()

    def test_historical_scope_drift(self):
        for path in self.root.iterdir():
            path.unlink()
        self.expected = [self.record(["src/a.py", "src/b.py"])]
        with self.assertRaisesRegex(ScopeError, "historical scope"):
            self.check()

    def test_gate_or_mode_drift(self):
        self.task["approved_gates"] = []
        with self.assertRaisesRegex(ScopeError, "gate missing"):
            self.check()
        self.task["mode"] = "autonomous"
        with self.assertRaisesRegex(ScopeError, "supervised"):
            self.check()

    def test_unsupported_step_and_changed_approval(self):
        with self.assertRaisesRegex(ScopeError, "order or membership"):
            self.check(approved_steps=list(reversed(self.approved)))
        self.task["steps"][2]["from_decompose"] = False
        with self.assertRaisesRegex(ScopeError, "unreviewed"):
            self.check()

    def test_history_count_and_current_drift(self):
        with self.assertRaisesRegex(ScopeError, "attempt counts"):
            self.check(expected=[])
        with self.assertRaisesRegex(ScopeError, "current inventory"):
            self.check(current=self.initial)

    def test_dependency_and_identity_drift(self):
        with self.assertRaisesRegex(ScopeError, "task identity"):
            self.check(approved_task_id="other")
        self.task["steps"][1]["depends_on"] = ["t002"]
        with self.assertRaisesRegex(ScopeError, "dependencies"):
            self.check()


if __name__ == "__main__":
    unittest.main()
