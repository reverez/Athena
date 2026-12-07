"""Combined-tree synthetic Git capture through candidate and settlement review."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_export
from export import capture

ROOT = Path(__file__).resolve().parents[2]
DEPENDENCY = ROOT
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(DEPENDENCY / "benchmarks" / "selfdev_taskpack"))
sys.path.insert(0, str(ROOT / "benchmarks" / "selfdev_settlement"))

from taskpack import PackError, SCHEMA, pack_digest, sha
from draft import build_reviewed_draft
from task_receipt import review_task_receipt
from materialize import stage, inventory
from runtime_handoff import review_prepared_copy
from hermeslab import context, tasks, workflows
from composition import review_completed_slot
from test_settlement import fixture as settlement_fixture


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_export.GitExportTests("test_exact_allowlist_and_digest")
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.paths = ["docs/example.md", "utils/helper.py"]
        self.expected = {"docs/example.md": sha(b"original\n"),
                         "utils/helper.py": sha(b"def f(): return 1\n")}
        self.pack = {"schema": SCHEMA, "issue": 42, "milestone": "m1",
                     "claim": "fixture-owner", "base_sha": self.fixture.commit,
                     "stable_sha": "b"*40, "lane": "D1",
                     "objective": "Clarify fixture documentation", "exclusions": ["No code changes"],
                     "source_sha256": self.expected.copy(), "writable_paths": ["docs/example.md"],
                     "public_check_ids": ["docs-links"],
                     "budget": {"target_minutes": 30, "hard_minutes": 45, "attempts": 2,
                                "attended": True, "network": False, "apply_to_source": False}}
        self.pin = pack_digest(self.pack)
        self.registry = {"docs-links": ["python", "-B", "-m", "unittest"]}
        self.private = {"manifest_sha256": self.pin, "evaluator_sha256": "c"*64,
                        "reviewer_id": "fixture-reviewer"}

    def extract(self, revision=None):
        return capture(self.fixture.repo, self.fixture.git,
                       revision or self.fixture.commit, self.paths)

    def reviewed(self, exported):
        # The external reviewer binds the receipt to the original requested revision
        # before passing bytes to the existing pack/draft API. Never generate the
        # expected manifest from the candidate's own returned capture.
        if exported["receipt"]["base_sha"] != self.pack["base_sha"]:
            raise PackError("source receipt revision mismatch")
        if exported["source_sha256"] != self.expected:
            raise PackError("source receipt manifest mismatch")
        return build_reviewed_draft(
            self.pack, exported["files"], expected_pack_sha256=self.pin,
            allowed_source_paths=self.paths, allowed_writable_paths=["docs/example.md"],
            allowed_check_ids=["docs-links"], private_reference=self.private,
            check_registry=self.registry, expected_registry_sha256=pack_digest(self.registry),
            max_agent_turns=10)

    def test_actual_export_to_review_only_draft(self):
        exported = self.extract()
        report = self.reviewed(exported)
        self.assertEqual(report["manifest_sha256"], self.pin)
        self.assertFalse(exported["execution_authorized"])
        self.assertFalse(report["submission_authorized"])
        draft = report["draft"]
        self.assertEqual(draft["mode"], "supervised")
        self.assertEqual([s["kind"] for s in draft["steps"]],
                         ["inspect", "agent", "verify", "deliver"])
        self.assertEqual(draft["steps"][1]["allowed_files"], ["docs/example.md"])
        self.assertTrue(draft["steps"][1]["from_decompose"])
        self.assertFalse(draft["permissions"]["network"])
        self.assertFalse(draft["permissions"]["apply_to_source"])
        self.assertNotIn("c"*64, str(report))

    def test_dirty_worktree_cannot_replace_reviewed_bytes(self):
        before = self.reviewed(self.extract())
        self.fixture.put("docs/example.md", b"unreviewed worktree edit\n")
        self.fixture.put("docs/untracked.md", b"untracked\n")
        self.assertEqual(self.reviewed(self.extract()), before)

    def test_new_commit_even_with_same_approved_bytes_rejected(self):
        self.fixture.put("docs/unrelated.md", b"unrelated new commit\n")
        self.fixture.run_git("add", "docs/unrelated.md")
        other = self.fixture.commit_now()
        out = self.extract(other)
        self.assertEqual(out["source_sha256"], self.expected)
        with self.assertRaisesRegex(PackError, "revision mismatch"):
            self.reviewed(out)

    def test_tampered_exported_bytes_cannot_pass_manifest(self):
        exported = self.extract()
        exported["files"]["docs/example.md"] = b"modified after export\n"
        with self.assertRaises(PackError):
            self.reviewed(exported)


    def synthetic_delivery(self, out_of_scope=False):
        """Real source/copy/diff bytes; deliberately fabricated terminal check verdicts."""
        exported = self.extract()
        reviewed = self.reviewed(exported)
        draft = reviewed["draft"]
        tmp = tempfile.TemporaryDirectory(prefix="athena-combined-contract-")
        self.addCleanup(tmp.cleanup)
        parent = Path(tmp.name).resolve()
        scratch = parent / "scratch"
        scratch.mkdir()
        source_pin = exported["receipt_sha256"]  # retained fixture receipt, not independent real custody
        staged = stage(exported, scratch, expected_commit=self.fixture.commit,
                       expected_manifest=self.expected, expected_receipt_sha256=source_pin)
        source = Path(staged["source_root"])
        task_id = "t-20261206-151000-abcd"
        task_root = parent / "fixture-tasks"
        workspace = task_root / task_id / "workspace"
        baseline = task_root / task_id / "baseline"
        tasks.copy_source(source, workspace)
        with patch.object(tasks, "TASKS", task_root):
            tasks.snapshot({"id": task_id, "workspace": str(workspace)})
        pre = review_prepared_copy(staged, expected_root=source, expected_commit=self.fixture.commit,
                 expected_manifest=self.expected, expected_receipt_sha256=source_pin,
                 workspace_root=workspace, baseline_root=baseline)
        self.assertFalse(pre["publication_authorized"])
        self.assertFalse((workspace.parent / "task.json").exists())
        # A deterministic fixture edit stands in for candidate generation; no runner or model.
        (workspace / "docs/example.md").write_bytes(b"Revised example\n")
        if out_of_scope:
            (workspace / "utils/helper.py").write_bytes(b"def f(): return 2\n")
        base_map, _ = inventory(baseline)
        candidate_map, _ = inventory(workspace)
        self.assertEqual(base_map, self.expected)
        self.assertEqual(inventory(source)[0], self.expected)
        base = {name: (baseline / name).read_bytes() for name in base_map}
        candidate = {name: (workspace / name).read_bytes() for name in candidate_map}
        patch_text, changes = context.diff(baseline, workspace)
        artifacts = {"changes.patch": patch_text.encode("utf-8"),
                     "changed-files.json": json.dumps(changes).encode("utf-8")}
        runtime_digest = tasks.candidate_digest(workspace)
        steps = copy.deepcopy(workflows.with_independent_check(draft["steps"]))
        for step in steps:
            step.update(status="done", attempts=1, result={})
            if step["id"] == "verify":
                step["result"] = {"all_passed": True, "commands": [
                    {"command": [sys.executable, *check["command"][1:]],
                     "returncode": 0, "timed_out": False, "cancelled": False}
                    for check in draft["acceptance"]]}
            elif step["id"] == "independent-verify":
                step["result"] = {"all_passed": True, "returncode": 0, "reason": None,
                                  "sha256": self.private["evaluator_sha256"],
                                  "candidate_sha256": runtime_digest}
            elif step["id"] == "deliver":
                step["result"] = {"changed_files": len(changes),
                                  "patch_bytes": len(artifacts["changes.patch"])}
        task = {**{k: copy.deepcopy(draft[k]) for k in
                   ("objective", "workflow", "mode", "acceptance", "criteria", "permissions")},
                "schema": 1, "id": task_id, "status": "done", "runner": None,
                "error": None, "result": {"verified": True, "warnings": []},
                "approved_gates": ["decomposition"], "steps": steps,
                "independent_check": {"sha256": self.private["evaluator_sha256"]},
                "source_copy": {"bytes": 0, "skipped_large": []}}
        raw = json.dumps(task).encode("utf-8")
        options = dict(pack_options=dict(expected_pack_sha256=self.pin,
                           allowed_source_paths=self.paths, allowed_writable_paths=["docs/example.md"],
                           allowed_check_ids=["docs-links"], private_reference=self.private),
                       draft=draft, expected_draft_sha256=reviewed["draft_sha256"],
                       expected_candidate_inventory_sha256=pack_digest(candidate_map),
                       runtime_candidate_sha256=runtime_digest, task_raw=raw, task_pin=sha(raw),
                       expected_task_id=task_id, expected_python_executable=sys.executable,
                       delivery_artifacts=artifacts, delivery_pins={k: sha(v) for k,v in artifacts.items()})
        return base, candidate, options

    def test_full_source_to_delivery_review_contract(self):
        base, candidate, options = self.synthetic_delivery()
        report = review_task_receipt(self.pack, base, candidate, **options)
        self.assertEqual(report["status"], "delivery_review_required")
        self.assertEqual(report["changed_paths"], ["docs/example.md"])
        self.assertFalse(report["promotion_authorized"])
        self.assertFalse(report["cleanup_verified"])

    def test_full_chain_out_of_scope_edit_refused_even_with_coherent_receipts(self):
        base, candidate, options = self.synthetic_delivery(out_of_scope=True)
        with self.assertRaises(PackError):
            review_task_receipt(self.pack, base, candidate, **options)

    def test_full_chain_through_settlement_composition(self):
        base, candidate, options = self.synthetic_delivery()
        task = json.loads(options.pop("task_raw"))
        options.pop("task_pin")
        task_id = options.pop("expected_task_id")
        simple_task, session, observer = settlement_fixture()
        task["session_cleanup"] = simple_task["session_cleanup"]
        task.update(created=simple_task["created"], updated=simple_task["updated"])
        tb = json.dumps(task).encode("utf-8")
        sb = json.dumps(session).encode("utf-8")
        observer.update(task_id=task_id, task_sha256=sha(tb), session_sha256=sha(sb))
        ob = json.dumps(observer).encode("utf-8")
        args = dict(task_raw=tb, task_pin=sha(tb), expected_task_id=task_id,
                    session_raw=sb, session_pin=sha(sb), observer_raw=ob, observer_pin=sha(ob),
                    expected_receipt_path=observer["receipt_reference"], delivery_options=options)
        report = review_completed_slot(self.pack, base, candidate, **args)
        self.assertEqual(report["status"], "combined_evidence_review_required")
        self.assertFalse(report["cleanup_verified"])
        self.assertFalse(report["promotion_authorized"])

    def test_full_chain_stale_task_receipt_refused(self):
        base, candidate, options = self.synthetic_delivery()
        options["task_raw"] += b" "
        with self.assertRaisesRegex(PackError, "receipt byte pin"):
            review_task_receipt(self.pack, base, candidate, **options)


if __name__ == "__main__":
    unittest.main()
