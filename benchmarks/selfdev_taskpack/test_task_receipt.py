import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hermeslab import tasks, workflows
from task_receipt import review_task_receipt
from taskpack import PackError, sha
from test_delivery import example


def fixture_receipt():
    pack, base, candidate, options = example()
    draft = options["draft"]
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for name, raw in candidate.items():
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(raw)
        runtime_digest = tasks.candidate_digest(root)
    steps = copy.deepcopy(workflows.with_independent_check(draft["steps"]))
    for step in steps:
        step.update(status="done", attempts=1, result={})
        if step["id"] == "verify":
            step["result"] = {"all_passed": True, "commands": [
                {"command": [sys.executable, *check["command"][1:]],
                 "returncode": 0, "timed_out": False, "cancelled": False}
                for check in draft["acceptance"]]}
        if step["id"] == "independent-verify":
            step["result"] = {"all_passed": True, "returncode": 0, "reason": None,
                              "candidate_sha256": runtime_digest,
                              "sha256": options["pack_options"]["private_reference"]["evaluator_sha256"]}
        if step["id"] == "deliver":
            step["result"] = {"changed_files": 1, "patch_bytes": len(options["artifacts"]["changes.patch"])}
    task = {**{k: copy.deepcopy(draft[k]) for k in
               ("objective", "workflow", "mode", "acceptance", "criteria", "permissions")},
            "schema": 1, "id": "t-20261206-151000-abcd", "status": "done", "runner": None,
            "error": None, "result": {"verified": True, "warnings": []},
            "approved_gates": ["decomposition"], "steps": steps,
            "independent_check": {"sha256": options["pack_options"]["private_reference"]["evaluator_sha256"]}, "source_copy": {"bytes": 0, "skipped_large": []}}
    artifacts = {k: v for k, v in options.pop("artifacts").items() if k != "independent-result.json"}
    options.pop("artifact_pins")
    options.update(runtime_candidate_sha256=runtime_digest, expected_task_id=task["id"],
                   expected_python_executable=sys.executable,
                   delivery_artifacts=artifacts, delivery_pins={k: sha(v) for k,v in artifacts.items()})
    return pack, base, candidate, options, task


def check(pack, base, candidate, options, task):
    raw = json.dumps(task).encode()
    return review_task_receipt(pack, base, candidate, **options, task_raw=raw, task_pin=sha(raw))


class ReceiptTests(unittest.TestCase):
    def test_runtime_digest_and_actual_step_contract(self):
        p, b, c, kw, t = fixture_receipt()
        result = check(p, b, c, kw, t)
        self.assertEqual(result["status"], "delivery_review_required")
        self.assertEqual(result["runtime_candidate_sha256"], kw["runtime_candidate_sha256"])
        self.assertFalse(result["promotion_authorized"])
        self.assertFalse(result["cleanup_verified"])

    def test_task_bytes_and_identity(self):
        p, b, c, kw, t = fixture_receipt()
        raw = json.dumps(t).encode()
        with self.assertRaises(PackError):
            review_task_receipt(p, b, c, **kw, task_raw=raw+b" ", task_pin=sha(raw))
        t["id"] = "t-20261206-151000-eeee"
        with self.assertRaises(PackError):
            check(p, b, c, kw, t)

    def test_terminal_completion_and_gate(self):
        for change in ({"status": "needs-review"}, {"runner": {"pid": 1}},
                       {"result": {"verified": False}}, {"approved_gates": []}):
            p, b, c, kw, t = fixture_receipt()
            with self.assertRaises(PackError):
                check(p, b, c, kw, t | change)

    def test_scope_and_attempt_drift(self):
        for change in ({"allowed_files": ["other.py"]}, {"attempts": 3},
                       {"status": "skipped"}, {"self_check": True}):
            p, b, c, kw, t = fixture_receipt()
            t["steps"][1].update(change)
            with self.assertRaises(PackError):
                check(p, b, c, kw, t)

    def test_public_check_receipt_binding(self):
        for change in ({"command": ["other"]}, {"returncode": True},
                       {"cancelled": True}, {"timed_out": True}):
            p, b, c, kw, t = fixture_receipt()
            t["steps"][2]["result"]["commands"][0].update(change)
            with self.assertRaises(PackError):
                check(p, b, c, kw, t)

    def test_coherent_wrong_runtime_digest_in_final_receipt(self):
        p, b, c, kw, t = fixture_receipt()
        wrong = sha(b"other candidate")
        kw["runtime_candidate_sha256"] = wrong
        t["steps"][3]["result"]["candidate_sha256"] = wrong
        with self.assertRaisesRegex(PackError, "runtime candidate digest"):
            check(p, b, c, kw, t)

    def test_independent_verdict_and_delivery_counts(self):
        for index, change in ((3, {"candidate_sha256": "a"*64}),
                              (3, {"all_passed": False}),
                              (4, {"patch_bytes": 0}), (4, {"changed_files": 2})):
            p, b, c, kw, t = fixture_receipt()
            t["steps"][index]["result"].update(change)
            with self.assertRaises(PackError):
                check(p, b, c, kw, t)


class ReceiptReviewFindingTests(unittest.TestCase):
    """Fresh-context review of #110 (separate Claude agent; self-review, not external review)."""

    def refused(self, change, message=None):
        p, b, c, kw, t = fixture_receipt()
        change(t, kw)
        with self.assertRaises(PackError) as caught:
            check(p, b, c, kw, t)
        if message:
            self.assertIn(message, str(caught.exception))

    def test_authority_bearing_draft_fields_must_match(self):
        # M18: permissions grant authority; acceptance and criteria define success.
        self.refused(lambda t, kw: t["permissions"].update(network=True), "task draft mismatch:permissions")
        self.refused(lambda t, kw: t["acceptance"].append({"id": "extra", "command": ["python", "-V"]}),
                     "task draft mismatch:acceptance")
        self.refused(lambda t, kw: t.update(criteria=t["criteria"] + ["also anything"]), "task draft mismatch:criteria")

    def test_type_confusion_is_refused(self):
        # N1: 0 == False and 1 == True under ==; canonical comparison tells them apart.
        self.refused(lambda t, kw: t["permissions"].update(network=0), "permissions")
        self.refused(lambda t, kw: t["permissions"].update(workspace_only=1), "permissions")
        self.refused(lambda t, kw: t["steps"][-2].update(independent_check=1), "step contract mismatch")

    def test_unknown_fields_gates_and_copy_are_refused(self):
        self.refused(lambda t, kw: t.update(applied_to_source=True), "unexpected task fields:applied_to_source")
        self.refused(lambda t, kw: t.update(approved_gates=["decomposition", "apply"]), "approved gates")
        self.refused(lambda t, kw: t.update(awaiting_gate="plan"), "approved gates")
        self.refused(lambda t, kw: t["source_copy"].update(skipped_large=["big.bin"]), "skipped source files")
        self.refused(lambda t, kw: t.pop("source_copy"), "skipped source files")
        self.refused(lambda t, kw: t["steps"][1].update(model_override="cloud-model"), "model override")

    def test_evaluator_pin_and_private_reference(self):
        # M5 and N3: the task's verifier pin, and a missing private reference as a PackError.
        self.refused(lambda t, kw: t.update(independent_check={"sha256": "e" * 64}), "evaluator pin")
        self.refused(lambda t, kw: kw["pack_options"].pop("private_reference"), "private evaluator reference")


if __name__ == "__main__":
    unittest.main()
