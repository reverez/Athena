"""Full prepared-plan pin and real receipt review, without launching a runner."""
from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest

from factory.scope_audit import ScopeError, manifest_digest
from factory.scope_plan import freeze_plan, review_pinned_task
from factory.scope_receipts import begin, finish
from hermeslab.workflows import _s, with_independent_check


def h(s):
    return hashlib.sha256(s).hexdigest()


class PlanPinTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.verifier = b"assert True\n"
        self.before = {"src/app.py": h(b"old")}
        self.after = {"src/app.py": h(b"new")}
        self.initial = manifest_digest(self.before)
        steps = with_independent_check([
            _s("inspect", "Collect context", "inspect"),
            _s("t001", "Edit app", "agent", ["inspect"], instructions="Implement reviewed feature.",
               from_decompose=True, allowed_files=["src/app.py"]),
            _s("verify", "Public checks", "verify", ["t001"], fixes="t001"),
            _s("deliver", "Deliver patch", "deliver", ["verify"]),
        ])
        self.task = {"schema": 1, "id": "task-1", "created": "fixture", "updated": "fixture",
                     "objective": "Implement feature", "workflow": "project", "mode": "supervised",
                     "source": "fixture-source", "workspace": "fixture-workspace",
                     "source_copy": {"bytes": 3, "skipped_large": []},
                     "acceptance": [{"kind": "command", "command": "python -B check.py"}],
                     "criteria": ["feature works"],
                     "permissions": {"workspace_only": True, "apply_to_source": False,
                                     "network": False, "max_agent_turns": 14, "max_attempts": 2},
                     "independent_check": {"sha256": h(self.verifier)}, "steps": steps,
                     "status": "queued", "runner": None, "result": None, "error": None}
        self.pin = freeze_plan(self.task, initial_sha256=self.initial, verifier_bytes=self.verifier)
        self.pristine = deepcopy(self.task)
        self.task.update(status="interrupted", updated="later", approved_gates=["decomposition"])
        for step in self.task["steps"][:2]:
            step.update(status="done", attempts=1, started="start", finished="end", result={})
        self.task["steps"][1].update(model="qwen-flash-next", route_reason="fixture")
        key = dict(task_id="task-1", step_id="t001", attempt=1)
        start = begin(self.directory, **key, allowed_files=["src/app.py"], before=self.before)
        end = finish(self.directory, **key, start_sha256=start, after=self.after, outcome="completed")
        self.history = [{"step_id": "t001", "attempt": 1, "start_sha256": start, "finish_sha256": end}]

    def check(self, task=None, **overrides):
        args = dict(expected_plan_sha256=self.pin, initial_sha256=self.initial,
                    verifier_bytes=self.verifier, expected=self.history, current=self.after)
        args.update(overrides)
        return review_pinned_task(self.task if task is None else task, self.directory, **args)

    def test_real_workflow_shape_and_receipts(self):
        result = self.check()
        self.assertEqual(result["plan_status"], "static_plan_matched")
        self.assertEqual(result["settled_scoped_steps"], ["t001"])
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["resume_authorized"])

    def test_changed_instructions_dependencies_or_scope_refused(self):
        for field, value in (("instructions", "different instructions"), ("depends_on", []),
                             ("allowed_files", ["src/other.py"]), ("max_attempts", 3)):
            task = deepcopy(self.task)
            task["steps"][1][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ScopeError, "static task plan"):
                self.check(task)

    def test_changed_commands_criteria_roots_or_objective_refused(self):
        for field, value in (("acceptance", []), ("criteria", []), ("workspace", "other"),
                             ("source", "other"), ("objective", "different")):
            task = deepcopy(self.task)
            task[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ScopeError, "static task plan"):
                self.check(task)

    def test_permission_drift(self):
        task = deepcopy(self.task)
        task["permissions"]["network"] = True
        with self.assertRaisesRegex(ScopeError, "permissions"):
            self.check(task)
        task["permissions"]["network"] = False
        task["permissions"]["max_agent_turns"] = 99
        with self.assertRaisesRegex(ScopeError, "static task plan"):
            self.check(task)

    def test_verifier_bytes_and_coherent_repin_refused(self):
        with self.assertRaisesRegex(ScopeError, "verifier bytes"):
            self.check(verifier_bytes=b"assert False")
        task = deepcopy(self.task)
        new = b"assert False"
        task["independent_check"]["sha256"] = h(new)
        with self.assertRaisesRegex(ScopeError, "static task plan"):
            self.check(task, verifier_bytes=new)

    def test_unknown_control_fields_and_gate_drift(self):
        task = deepcopy(self.task)
        task["steps"][1]["model_override"] = "other"
        with self.assertRaisesRegex(ScopeError, "unsupported step fields"):
            self.check(task)
        task = deepcopy(self.task)
        task["skip_review"] = True
        with self.assertRaisesRegex(ScopeError, "unsupported task fields"):
            self.check(task)
        task = deepcopy(self.task)
        task["approved_gates"] = []
        with self.assertRaisesRegex(ScopeError, "gate missing"):
            self.check(task)

    def test_pristine_only_freeze(self):
        with self.assertRaisesRegex(ScopeError, "already active"):
            freeze_plan(self.task, initial_sha256=self.initial, verifier_bytes=self.verifier)
        task = deepcopy(self.pristine)
        task["steps"][1]["attempts"] = 1
        with self.assertRaisesRegex(ScopeError, "not pristine"):
            freeze_plan(task, initial_sha256=self.initial, verifier_bytes=self.verifier)

    def test_baseline_pin_and_missing_plan_pin(self):
        with self.assertRaisesRegex(ScopeError, "static task plan"):
            self.check(initial_sha256="0"*64)
        with self.assertRaisesRegex(ScopeError, "plan pin"):
            self.check(expected_plan_sha256=None)


if __name__ == "__main__":
    unittest.main()
