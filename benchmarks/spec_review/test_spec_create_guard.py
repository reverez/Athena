import copy
import unittest

from factory.spec_create_guard import preflight, check_prepared
from hermeslab import workflows
from test_spec_submission import inputs, capture_of


def fixture():
    args = inputs()
    source = args.pop("capture")
    d = args["proposed_draft"]
    task = {k: copy.deepcopy(d[k]) for k in
            ("objective", "workflow", "mode", "acceptance", "criteria")}
    task.update(steps=workflows.with_independent_check(copy.deepcopy(d["steps"])),
                permissions={"workspace_only": True, "apply_to_source": False,
                             "network": False, "max_agent_turns": 14,
                             "max_attempts": 2, **d["permissions"]},
                status="queued", runner=None,
                independent_check={"sha256": args["expected"]["verifier_sha256"]},
                source_copy={"bytes": source["bytes"], "skipped_large": []})
    return args | {"source_capture": source, "workspace_capture": copy.deepcopy(source),
                   "baseline_capture": copy.deepcopy(source), "prepared_task": task,
                   "pinned_verifier_bytes": args["verifier_bytes"]}


class CreateGuardTests(unittest.TestCase):
    def test_matching_prepared_task_remains_review_only(self):
        out = check_prepared(**fixture())
        self.assertEqual(out["prepared_consistency"], "matched")
        self.assertFalse(out["submission_authorized"])
        self.assertFalse(out["publication_authorized"])

    def test_excluded_source_dirs_even_if_reviewed(self):
        for path in (".git/fixture", "build/result", "src/.HermesLab-data/x", "src/VENV/x"):
            args = fixture()
            inv = args["source_capture"]["inventory"] | {path: "f"*64}
            cap = capture_of(inv)
            args["source_capture"] = cap
            args["expected"]["inventory_sha256"] = cap["inventory_sha256"]
            sub = {k: v for k, v in args.items() if k not in (
                "workspace_capture", "baseline_capture", "prepared_task", "pinned_verifier_bytes")}
            with self.subTest(path=path), self.assertRaises(ValueError):
                preflight(**sub)

    def test_workspace_and_baseline_drift(self):
        for name in ("workspace_capture", "baseline_capture"):
            args = fixture()
            inv = args[name]["inventory"] | {"extra.py": "f"*64}
            args[name] = capture_of(inv)
            with self.assertRaises(ValueError):
                check_prepared(**args)

    def test_pinned_verifier_drift(self):
        args = fixture()
        args["pinned_verifier_bytes"] += b"changed"
        with self.assertRaises(ValueError):
            check_prepared(**args)
        args = fixture()
        args["prepared_task"]["independent_check"]["sha256"] = "f"*64
        with self.assertRaises(ValueError):
            check_prepared(**args)

    def test_task_payload_drift(self):
        for changes in ({"mode": "autonomous"}, {"criteria": []},
                        {"acceptance": []}, {"runner": {"pid": 1}},
                        {"approved_gates": ["decomposition"]}, {"status": "running"}):
            args = fixture()
            args["prepared_task"].update(changes)
            with self.assertRaises(ValueError):
                check_prepared(**args)

    def test_permissions_and_steps_drift(self):
        for key, value in (("workspace_only", 1), ("network", True), ("max_attempts", 3)):
            args = fixture()
            args["prepared_task"]["permissions"][key] = value
            with self.assertRaises(ValueError):
                check_prepared(**args)
        args = fixture()
        args["prepared_task"]["steps"] = args["proposed_draft"]["steps"]
        with self.assertRaises(ValueError):
            check_prepared(**args)

    def test_copy_report_refuses_omissions(self):
        for report in ({"bytes": 1000, "skipped_large": ["x"]},
                       {"bytes": 999, "skipped_large": []}):
            args = fixture()
            args["prepared_task"]["source_copy"] = report
            with self.assertRaises(ValueError):
                check_prepared(**args)


if __name__ == "__main__":
    unittest.main()
