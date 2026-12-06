"""Real receipt tests for the one initial coordinator metadata transition."""
from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest

from factory.scope_audit import ScopeError, manifest_digest
from factory.scope_plan import freeze_plan
from factory.scope_receipts import begin, finish
from factory.scope_inspect import CONTEXT_PATH, record_inspect, review_inspected_task
from hermeslab.workflows import _s, with_independent_check


def h(data):
    return hashlib.sha256(data).hexdigest()


class InspectTransitionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.transitions = root / "transitions"
        self.attempts = root / "attempts"
        self.transitions.mkdir()
        self.attempts.mkdir()
        self.verifier = b"assert True\n"
        self.context = b"# Context\r\nOriginal source.\r\n"
        self.before = {"app.py": h(b"old")}
        self.after = {**self.before, CONTEXT_PATH: h(self.context)}
        self.initial = manifest_digest(self.before)
        self.task = {
            "schema": 1, "id": "task-1", "created": "fixture", "updated": "fixture",
            "objective": "Edit app", "workflow": "project", "mode": "supervised",
            "source": "fixture-source", "workspace": "fixture-workspace",
            "source_copy": {"bytes": 3, "skipped_large": []},
            "acceptance": [{"kind": "command", "command": "python -B check.py"}],
            "criteria": ["works"], "permissions": {"workspace_only": True,
                "apply_to_source": False, "network": False, "max_agent_turns": 14,
                "max_attempts": 2}, "independent_check": {"sha256": h(self.verifier)},
            "status": "queued", "runner": None, "result": None, "error": None,
            "steps": with_independent_check([
                _s("inspect", "Collect context", "inspect"),
                _s("t001", "Edit", "agent", ["inspect"], from_decompose=True,
                   instructions="Edit app only.", allowed_files=["app.py"]),
                _s("verify", "Public tests", "verify", ["t001"], fixes="t001"),
                _s("deliver", "Deliver", "deliver", ["verify"]),
            ]),
        }
        self.pin = freeze_plan(self.task, initial_sha256=self.initial, verifier_bytes=self.verifier)
        self.task.update(status="interrupted", approved_gates=["decomposition"])
        self.task["steps"][0].update(status="done", attempts=1)

    def record(self, **kw):
        args = dict(expected_plan_sha256=self.pin, initial_sha256=self.initial,
                    verifier_bytes=self.verifier, before=self.before,
                    after=self.after, context_bytes=self.context)
        args.update(kw)
        return record_inspect(self.task, self.transitions, **args)

    def review(self, pin, **kw):
        args = dict(expected_plan_sha256=self.pin, initial_sha256=self.initial,
                    verifier_bytes=self.verifier, inspect_sha256=pin,
                    context_bytes=self.context, expected=[], current=self.after)
        args.update(kw)
        return review_inspected_task(self.task, self.transitions, self.attempts, **args)

    def test_initial_transition_before_first_agent(self):
        pin = self.record()
        report = self.review(pin)
        self.assertEqual(report["inspect_status"], "initial_transition_matched")
        self.assertEqual(report["pending_scoped_steps"], ["t001"])
        self.assertFalse(report["execution_authorized"])
        self.assertFalse(report["resume_authorized"])

    def test_continuity_into_completed_agent_attempt(self):
        pin = self.record()
        candidate = {**self.after, "app.py": h(b"new")}
        key = dict(task_id="task-1", step_id="t001", attempt=1)
        start = begin(self.attempts, **key, allowed_files=["app.py"], before=self.after)
        end = finish(self.attempts, **key, start_sha256=start, after=candidate, outcome="completed")
        self.task["steps"][1].update(status="done", attempts=1)
        report = self.review(pin, current=candidate, expected=[
            {"step_id": "t001", "attempt": 1, "start_sha256": start, "finish_sha256": end}])
        self.assertEqual(report["settled_scoped_steps"], ["t001"])
        self.assertEqual(report["candidate_sha256"], manifest_digest(candidate))

    def test_extra_changes_or_missing_context_refused(self):
        for after in (self.before, {**self.after, "app.py": h(b"changed")},
                      {**self.after, ".hermeslab/extra.py": h(b"x")},
                      {CONTEXT_PATH: h(self.context)}):
            with self.subTest(after=after), self.assertRaisesRegex(ScopeError, "exact new context"):
                self.record(after=after)
        self.assertEqual(list(self.transitions.iterdir()), [])

    def test_context_must_match_observed_bytes(self):
        with self.assertRaisesRegex(ScopeError, "exact new context"):
            self.record(context_bytes=b"different")
        pin = self.record()
        with self.assertRaisesRegex(ScopeError, "exact new context"):
            self.review(pin, context_bytes=b"different")

    def test_original_baseline_and_plan_pins_cannot_be_replaced(self):
        with self.assertRaisesRegex(ScopeError, "original baseline"):
            self.record(before={"app.py": h(b"changed")})
        pin = self.record()
        self.task["steps"][1]["instructions"] = "different"
        with self.assertRaisesRegex(ScopeError, "static task plan"):
            self.review(pin)

    def test_missing_or_corrupt_transition_refused(self):
        with self.assertRaises(ScopeError):
            self.review("0"*64)
        pin = self.record()
        receipt = next(self.transitions.iterdir())
        receipt.write_bytes(receipt.read_bytes() + b" ")
        with self.assertRaisesRegex(ScopeError, "differ from pin"):
            self.review(pin)

    def test_no_overwrite_and_no_late_record(self):
        self.record()
        with self.assertRaises(ScopeError):
            self.record()
        self.task["steps"][1].update(status="done", attempts=1)
        with self.assertRaisesRegex(ScopeError, "precede subsequent"):
            self.record()

    def test_current_context_drift_blocks_recovery(self):
        pin = self.record()
        with self.assertRaisesRegex(ScopeError, "current inventory"):
            self.review(pin, current={**self.after, CONTEXT_PATH: h(b"changed")})

    def test_inspect_status_must_be_settled(self):
        self.task["steps"][0]["status"] = "pending"
        with self.assertRaisesRegex(ScopeError, "completed initial inspect"):
            self.record()


if __name__ == "__main__":
    unittest.main()
