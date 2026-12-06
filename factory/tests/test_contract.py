"""The factory's view of the task contract must match the runtime's (read-only drift check)."""
import inspect
import re
import unittest
from pathlib import Path

from factory import contract
from factory.tests import NoNetwork
from hermeslab import tasks, workflows

ROOT = Path(__file__).resolve().parents[2]


class ContractDrift(NoNetwork):
    def test_step_shape_matches_runtime_builder(self):
        ours = contract.step("x", "X", "agent", ["inspect"], instructions="do")
        theirs = workflows._s("x", "X", "agent", ["inspect"], instructions="do")
        self.assertEqual(ours, theirs)
        self.assertEqual(set(contract.STEP_KEYS), set(workflows._s("a", "A", "inspect")))

    def test_runtime_workflows_validate_under_our_contract(self):
        for name in workflows.WORKFLOWS:
            acceptance = [contract.acceptance_command("python -B -m unittest")]
            steps = workflows.build(name, "objective", acceptance, has_source=True)
            self.assertEqual(contract.validate_steps(steps), [], name)

    def test_project_workflow_exists(self):
        self.assertIn("project", workflows.WORKFLOWS)  # drafts are submitted as workflow "project"

    def test_create_signature_accepts_draft_fields(self):
        params = inspect.signature(tasks.create).parameters
        for key in ("objective", "workflow", "steps", "mode", "acceptance", "criteria", "permissions"):
            self.assertIn(key, params)

    def test_documented_kinds_and_statuses(self):
        doc = (ROOT / "docs" / "runtime-interfaces.md").read_text(encoding="utf-8")
        kinds = re.search(r"kind: (inspect[a-z|]+),", doc).group(1).split("|")
        self.assertEqual(tuple(kinds), contract.STEP_KINDS)
        self.assertIn("mode: plan|supervised|autonomous", doc)

    def test_acceptance_shape_matches_cli_submit(self):
        src = inspect.getsource(__import__("hermeslab.__main__", fromlist=["cmd_submit"]).cmd_submit)
        self.assertIn('{"kind": "command", "command": c, "description": c}', src)
        self.assertEqual(contract.acceptance_command("c"), {"kind": "command", "command": "c", "description": "c"})


class ContractValidation(unittest.TestCase):
    def base(self):
        return [contract.step("inspect", "I", "inspect"),
                contract.step("t001", "T", "agent", ["inspect"], instructions="x"),
                contract.step("verify", "V", "verify", ["t001"], fixes="t001"),
                contract.step("deliver", "D", "deliver", ["verify"])]

    def test_valid(self):
        self.assertEqual(contract.validate_steps(self.base()), [])

    def test_forward_dependency_rejected(self):
        s = self.base()
        s[1]["depends_on"] = ["verify"]
        self.assertTrue(any("not an earlier step" in e for e in contract.validate_steps(s)))

    def test_unknown_kind_and_missing_deliver(self):
        s = self.base()[:-1]
        s[1]["kind"] = "shell"
        errs = contract.validate_steps(s)
        self.assertTrue(any("unknown kind" in e for e in errs))
        self.assertIn("last step must be deliver", errs)

    def test_agent_needs_instructions_and_ids_unique(self):
        s = self.base()
        s[1]["instructions"] = ""
        s[2]["id"] = "t001"
        errs = contract.validate_steps(s)
        self.assertTrue(any("need instructions" in e for e in errs))
        self.assertTrue(any("duplicate id" in e for e in errs))

    def test_permissions_cannot_be_loosened(self):
        draft = {"objective": "o", "workflow": "project", "mode": "supervised", "acceptance": [],
                 "criteria": [], "steps": self.base(), "permissions": {"network": True}}
        self.assertTrue(any("permissions" in e for e in contract.validate_draft(draft)))
        draft["permissions"] = {"apply_to_source": True}
        self.assertTrue(any("permissions" in e for e in contract.validate_draft(draft)))
        draft["permissions"] = {"max_agent_turns": 8}
        self.assertEqual(contract.validate_draft(draft), [])


if __name__ == "__main__":
    unittest.main()
