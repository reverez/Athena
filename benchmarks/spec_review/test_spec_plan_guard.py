import copy
import unittest

from factory.spec_plan_guard import check_plan
from test_spec_create_guard import fixture


def inputs():
    args = fixture()
    task = args["prepared_task"]
    task.update(schema=1, id="t-20261206-150000-1234",
                source="C:/fixture/source", workspace="C:/fixture/workspace")
    pins = {k: args["expected"][k] for k in ("draft_sha256", "verifier_sha256")}
    pins.update(task_id=task["id"], source=task["source"], workspace=task["workspace"])
    return {"task": task, "reviewed_draft": args["proposed_draft"],
            "expected": pins, "verifier_bytes": args["verifier_bytes"]}


class PlanGuardTests(unittest.TestCase):
    def test_mutable_runtime_fields_do_not_change_plan(self):
        args = inputs()
        args["task"]["steps"][0].update(status="done", attempts=1,
            model="deterministic", route_reason="inspect", started="start",
            finished="end", result={"context": "fixture"})
        result = check_plan(**args)
        self.assertTrue(result["immutable_plan_matches"])
        self.assertFalse(result["resume_authorized"])

    def test_instructions_scope_and_graph_drift(self):
        for key, value in (("instructions", "new work"), ("allowed_files", ["extra.py"]),
                           ("depends_on", []), ("max_attempts", 9), ("from_decompose", False),
                           ("feedback", "retry"), ("model_override", "other")):
            args = inputs()
            step = next(s for s in args["task"]["steps"] if s["kind"] == "agent")
            step[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_plan(**args)

    def test_task_contract_and_identity_drift(self):
        for key, value in (("objective", "different"), ("criteria", []),
                           ("acceptance", []), ("mode", "autonomous"),
                           ("source", "C:/other"), ("workspace", "C:/other"),
                           ("id", "t-20261206-150000-9999")):
            args = inputs()
            args["task"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_plan(**args)

    def test_permissions_and_verifier_drift(self):
        args = inputs()
        args["task"]["permissions"]["workspace_only"] = 1
        with self.assertRaises(ValueError):
            check_plan(**args)
        args = inputs()
        args["task"]["independent_check"]["sha256"] = "f"*64
        with self.assertRaises(ValueError):
            check_plan(**args)
        args = inputs()
        args["verifier_bytes"] += b"changed"
        with self.assertRaises(ValueError):
            check_plan(**args)

    def test_rewritten_draft_even_if_task_matches(self):
        args = inputs()
        args["reviewed_draft"]["objective"] = "new work"
        args["task"]["objective"] = "new work"
        with self.assertRaises(ValueError):
            check_plan(**args)

    def test_removed_or_reordered_independent_gate(self):
        args = inputs()
        args["task"]["steps"] = [s for s in args["task"]["steps"] if not s.get("independent_check")]
        with self.assertRaises(ValueError):
            check_plan(**args)
        args = inputs()
        args["task"]["steps"][-1], args["task"]["steps"][-2] = (
            args["task"]["steps"][-2], args["task"]["steps"][-1])
        with self.assertRaises(ValueError):
            check_plan(**args)


if __name__ == "__main__":
    unittest.main()
