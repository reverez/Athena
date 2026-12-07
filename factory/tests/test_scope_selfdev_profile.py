"""The #110 self-development profile in the #97 scope review: feature workflow and finished-task review."""
import unittest

from factory.scope_audit import ScopeError, manifest_digest
from factory.scope_plan import plan_digest
from factory.scope_receipts import begin, finish
from factory.tests.test_scope_inspect import InspectTransitionTests, h


class SelfdevProfileTests(unittest.TestCase):
    # Reuse the #97 inspect fixture without rerunning its tests.
    setUp = InspectTransitionTests.setUp
    record = InspectTransitionTests.record
    review = InspectTransitionTests.review

    def finished(self):
        """A completed single-attempt history and a task whose every step is done."""
        pin = self.record()
        candidate = {**self.after, "app.py": h(b"new")}
        key = dict(task_id="task-1", step_id="t001", attempt=1)
        start = begin(self.attempts, **key, allowed_files=["app.py"], before=self.after)
        end = finish(self.attempts, **key, start_sha256=start, after=candidate, outcome="completed")
        for step in self.task["steps"]:
            step.update(status="done", attempts=1)
        self.task.update(status="done", runner=None)
        expected = [{"step_id": "t001", "attempt": 1, "start_sha256": start, "finish_sha256": end}]
        return pin, candidate, expected

    def test_feature_workflow_is_accepted_and_bound(self):
        feature = dict(self.task, workflow="feature")
        pin = plan_digest(feature, initial_sha256=self.initial, verifier_bytes=self.verifier)
        self.assertNotEqual(pin, self.pin)
        for other in ("doc", "tdd-fix", "repo-analysis"):
            with self.subTest(other=other), self.assertRaisesRegex(ScopeError, "unsupported task profile"):
                plan_digest(dict(self.task, workflow=other), initial_sha256=self.initial,
                            verifier_bytes=self.verifier)

    def test_retrieve_is_a_static_bound_field(self):
        before = plan_digest(self.task, initial_sha256=self.initial, verifier_bytes=self.verifier)
        self.task["steps"][0]["retrieve"] = True
        after = plan_digest(self.task, initial_sha256=self.initial, verifier_bytes=self.verifier)
        self.assertNotEqual(before, after)

    def test_terminal_review_of_a_finished_task(self):
        pin, candidate, expected = self.finished()
        report = self.review(pin, current=candidate, expected=expected, terminal=True)
        self.assertEqual(report["settled_scoped_steps"], ["t001"])
        self.assertEqual(report["pending_scoped_steps"], [])
        self.assertEqual(report["candidate_sha256"], manifest_digest(candidate))
        self.assertFalse(report["execution_authorized"])
        self.assertFalse(report["resume_authorized"])

    def test_finished_task_still_refused_without_terminal(self):
        pin, candidate, expected = self.finished()
        with self.assertRaisesRegex(ScopeError, "outside recovery profile"):
            self.review(pin, current=candidate, expected=expected)

    def test_terminal_review_refuses_unfinished_or_running_tasks(self):
        pin, candidate, expected = self.finished()
        cases = [("runner", lambda t: t.update(runner="pid-1")),
                 ("status", lambda t: t.update(status="running")),
                 ("step", lambda t: t["steps"][-1].update(status="pending"))]
        for name, change in cases:
            with self.subTest(name):
                saved = {k: (dict(v) if isinstance(v, dict) else v) for k, v in self.task.items() if k != "steps"}
                steps = [dict(s) for s in self.task["steps"]]
                change(self.task)
                with self.assertRaisesRegex(ScopeError, "terminal review"):
                    self.review(pin, current=candidate, expected=expected, terminal=True)
                self.task.update(saved)
                self.task["steps"] = steps

    def test_terminal_flag_must_be_boolean(self):
        pin = self.record()
        with self.assertRaisesRegex(ScopeError, "boolean"):
            self.review(pin, terminal="yes")

    def test_terminal_review_still_checks_the_final_inventory(self):
        pin, candidate, expected = self.finished()
        with self.assertRaisesRegex(ScopeError, "current inventory"):
            self.review(pin, current={**candidate, "app.py": h(b"later edit")}, expected=expected, terminal=True)
