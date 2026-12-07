"""Synthetic tests for the Lead-side self-development pipeline (temporary Git repositories only).

Candidate generation is a scripted file edit and terminal check verdicts are fabricated fixtures, as in
the #110 integration contract: no runner, model, task publication or cleanup runs here.
"""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "selfdev_git_export"))
import pipeline  # noqa: E402  (also puts the selfdev module directories on sys.path)
from pipeline import PipelineError  # noqa: E402
import test_export  # noqa: E402
from export import ExportError, capture  # noqa: E402
from taskpack import PackError, SCHEMA, pack_digest, sha  # noqa: E402
from materialize import inventory  # noqa: E402
from hermeslab import context, tasks, workflows  # noqa: E402
from test_settlement import fixture as settlement_fixture  # noqa: E402

TASK_ID = "t-20261207-101500-abcd"


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.git = test_export.GitExportTests("test_exact_allowlist_and_digest")
        self.addCleanup(self.git.doCleanups)
        self.git.setUp()
        self.manifest = {"docs/example.md": sha(b"original\n"), "utils/helper.py": sha(b"def f(): return 1\n")}
        self.pack = {"schema": SCHEMA, "issue": 110, "milestone": "m1", "claim": "fixture-owner",
                     "base_sha": self.git.commit, "stable_sha": "b" * 40, "lane": "D1",
                     "objective": "Clarify fixture documentation", "exclusions": ["No code changes"],
                     "source_sha256": dict(self.manifest), "writable_paths": ["docs/example.md"],
                     "public_check_ids": ["docs-links"],
                     "budget": {"target_minutes": 30, "hard_minutes": 45, "attempts": 2,
                                "attended": True, "network": False, "apply_to_source": False}}
        self.pin = pack_digest(self.pack)
        self.registry = {"docs-links": ["python", "-B", "-m", "unittest"]}
        self.private = {"manifest_sha256": self.pin, "evaluator_sha256": "c" * 64, "reviewer_id": "fixture-reviewer"}
        self.policy = {"source_paths": sorted(self.manifest), "writable_paths": ["docs/example.md"],
                       "check_ids": ["docs-links"], "max_agent_turns": 10}
        tmp = tempfile.TemporaryDirectory(prefix="athena-pipeline-test-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()

    def prepare(self, **changes):
        args = dict(expected_pack_sha256=self.pin, policy=self.policy, check_registry=self.registry,
                    expected_registry_sha256=pack_digest(self.registry), private_reference=self.private,
                    repo=self.git.repo, git=self.git.git, scratch_parent=self.scratch)
        args.update(changes)
        return pipeline.prepare(changes.pop("pack", self.pack) if "pack" in changes else self.pack,
                                **{k: v for k, v in args.items() if k != "pack"})

    def copy_into_task(self, prep):
        root = self.tmp / "fixture-tasks"
        workspace, baseline = root / TASK_ID / "workspace", root / TASK_ID / "baseline"
        tasks.copy_source(Path(prep["staged"]["source_root"]), workspace)
        with patch.object(tasks, "TASKS", root):
            tasks.snapshot({"id": TASK_ID, "workspace": str(workspace)})
        return workspace, baseline

    def finished(self, prep, workspace, baseline, *, out_of_scope=False):
        """Scripted edit plus fabricated terminal verdicts; real native diff and candidate digest."""
        (workspace / "docs/example.md").write_bytes(b"Revised example\n")
        if out_of_scope:
            (workspace / "utils/helper.py").write_bytes(b"def f(): return 2\n")
        base = {n: (baseline / n).read_bytes() for n in inventory(baseline)[0]}
        cand_map = inventory(workspace)[0]
        cand = {n: (workspace / n).read_bytes() for n in cand_map}
        patch_text, changes = context.diff(baseline, workspace)
        artifacts = {"changes.patch": patch_text.encode("utf-8"),
                     "changed-files.json": json.dumps(changes).encode("utf-8")}
        digest = tasks.candidate_digest(workspace)
        draft = prep["draft"]
        steps = copy.deepcopy(workflows.with_independent_check(draft["steps"]))
        for step in steps:
            step.update(status="done", attempts=1, result={})
            if step["id"] == "verify":
                step["result"] = {"all_passed": True, "commands": [
                    {"command": [sys.executable, *c["command"][1:]], "returncode": 0, "timed_out": False,
                     "cancelled": False} for c in draft["acceptance"]]}
            elif step["id"] == "independent-verify":
                step["result"] = {"all_passed": True, "returncode": 0, "reason": None,
                                  "sha256": self.private["evaluator_sha256"], "candidate_sha256": digest}
            elif step["id"] == "deliver":
                step["result"] = {"changed_files": len(changes), "patch_bytes": len(artifacts["changes.patch"])}
        task = {**{k: copy.deepcopy(draft[k]) for k in
                   ("objective", "workflow", "mode", "acceptance", "criteria", "permissions")},
                "schema": 1, "id": TASK_ID, "status": "done", "runner": None, "error": None,
                "created": "2026-12-06T15:09:30+00:00", "updated": "2026-12-06T15:11:00+00:00",
                "result": {"verified": True, "warnings": []}, "approved_gates": ["decomposition"],
                "steps": steps, "independent_check": {"sha256": self.private["evaluator_sha256"]}, "source_copy": {"bytes": 0, "skipped_large": []},
                "session_cleanup": settlement_fixture()[0]["session_cleanup"]}
        raw = json.dumps(task).encode("utf-8")
        return dict(baseline=base, candidate=cand, candidate_inventory_sha256=pack_digest(cand_map),
                    runtime_candidate_sha256=digest, task_raw=raw, task_pin=sha(raw), task_id=TASK_ID,
                    python_executable=sys.executable, delivery_artifacts=artifacts,
                    delivery_pins={k: sha(v) for k, v in artifacts.items()})

    def settlement(self, evidence):
        _, session, observer = settlement_fixture()
        sb = json.dumps(session).encode("utf-8")
        observer.update(task_id=TASK_ID, task_sha256=evidence["task_pin"], session_sha256=sha(sb))
        ob = json.dumps(observer).encode("utf-8")
        return {"session_raw": sb, "session_pin": sha(sb), "observer_raw": ob, "observer_pin": sha(ob),
                "receipt_path": observer["receipt_reference"]}

    def run_to_settle(self, *, out_of_scope=False):
        prep = self.prepare()
        workspace, baseline = self.copy_into_task(prep)
        pipeline.check_copy(prep["record"], prep["record_sha256"], prep["staged"],
                            workspace_root=workspace, baseline_root=baseline)
        return prep, self.finished(prep, workspace, baseline, out_of_scope=out_of_scope)

    def settle(self, prep, evidence, **changes):
        args = dict(record=prep["record"], record_sha256=prep["record_sha256"], pack=self.pack,
                    draft=prep["draft"], private_reference=self.private, **evidence)
        args.update(changes)
        return pipeline.settle(args.pop("record"), args.pop("record_sha256"), args.pop("pack"),
                               args.pop("draft"), args.pop("private_reference"), **args)

    # prepare
    def test_prepare_produces_a_pinned_record_and_stage(self):
        prep = self.prepare()
        record = prep["record"]
        self.assertEqual(prep["record_sha256"], pipeline.record_digest(record))
        self.assertEqual(record["base_sha"], self.git.commit)
        self.assertEqual(record["source_sha256"], self.manifest)
        self.assertEqual(record["pack_sha256"], self.pin)
        self.assertEqual(record["draft_sha256"], pack_digest(prep["draft"]))
        self.assertEqual(inventory(Path(record["stage_root"]))[0], self.manifest)
        self.assertFalse(prep["submission_authorized"])
        self.assertNotIn(self.private["evaluator_sha256"], json.dumps(record))
        self.assertNotIn(self.private["evaluator_sha256"], json.dumps(prep["draft"]))
        self.assertEqual([s["kind"] for s in prep["draft"]["steps"]], ["inspect", "agent", "verify", "deliver"])

    def test_prepare_reads_the_pack_commit_not_the_worktree(self):
        self.git.put("docs/example.md", b"unreviewed worktree edit\n")
        self.assertEqual(self.prepare()["record"]["source_sha256"], self.manifest)

    def test_wrong_pack_pin_refused_before_git_is_queried(self):
        calls = []
        with self.assertRaisesRegex(PipelineError, "reviewed pin"):
            self.prepare(expected_pack_sha256="0" * 64, capture=lambda *a: calls.append(a))
        self.assertEqual(calls, [])
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_capture_of_another_revision_refused_before_staging(self):
        self.git.put("docs/unrelated.md", b"unrelated\n")
        self.git.run_git("add", "docs/unrelated.md")
        other = self.git.commit_now()

        def wrong_revision(repo, git, commit, paths):
            return capture(repo, git, other, paths)  # identical approved bytes, different revision

        with self.assertRaisesRegex(PipelineError, "revision differs"):
            self.prepare(capture=wrong_revision)
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_capture_with_other_bytes_refused_before_staging(self):
        def tampered(repo, git, commit, paths):
            out = capture(repo, git, commit, paths)
            out["source_sha256"] = dict(out["source_sha256"], **{"docs/example.md": sha(b"other\n")})
            return out

        with self.assertRaisesRegex(PipelineError, "manifest"):
            self.prepare(capture=tampered)
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_pack_whose_manifest_is_not_the_commit_is_refused(self):
        pack = dict(self.pack, source_sha256=dict(self.manifest, **{"docs/example.md": sha(b"never committed\n")}))
        with self.assertRaisesRegex(PipelineError, "manifest"):
            self.prepare(pack=pack, expected_pack_sha256=pack_digest(pack))
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_policy_paths_must_equal_the_pack_manifest(self):
        with self.assertRaisesRegex(PipelineError, "source paths"):
            self.prepare(policy=dict(self.policy, source_paths=["docs/example.md"]))
        with self.assertRaisesRegex(PipelineError, "policy"):
            self.prepare(policy=dict(self.policy, extra=True))

    def test_existing_reviewers_still_refuse_inside_prepare(self):
        with self.assertRaises(PackError):
            self.prepare(check_registry={"docs-links": ["python"], "other": ["x"]})
        with self.assertRaises(PackError):
            self.prepare(policy=dict(self.policy, writable_paths=["utils/helper.py"]))

    def test_missing_commit_is_an_export_error(self):
        pack = dict(self.pack, base_sha="d" * 40)
        with self.assertRaises(ExportError):
            self.prepare(pack=pack, expected_pack_sha256=pack_digest(pack))

    # check_copy
    def test_copy_checked_against_the_record(self):
        prep = self.prepare()
        workspace, baseline = self.copy_into_task(prep)
        report = pipeline.check_copy(prep["record"], prep["record_sha256"], prep["staged"],
                                     workspace_root=workspace, baseline_root=baseline)
        self.assertEqual(report["record_sha256"], prep["record_sha256"])
        self.assertFalse(report["publication_authorized"])

    def test_copy_refuses_an_edited_record_and_workspace_drift(self):
        prep = self.prepare()
        workspace, baseline = self.copy_into_task(prep)
        edited = dict(prep["record"], base_sha="e" * 40)
        with self.assertRaisesRegex(PipelineError, "retained pin"):
            pipeline.check_copy(edited, prep["record_sha256"], prep["staged"],
                                workspace_root=workspace, baseline_root=baseline)
        (workspace / "docs/example.md").write_bytes(b"edited before publication\n")
        with self.assertRaises(ValueError):
            pipeline.check_copy(prep["record"], prep["record_sha256"], prep["staged"],
                                workspace_root=workspace, baseline_root=baseline)

    # settle
    def test_settle_receipt_only(self):
        prep, evidence = self.run_to_settle()
        report = self.settle(prep, evidence)
        self.assertEqual(report["status"], "settled_review_required")
        self.assertEqual(report["review"]["changed_paths"], ["docs/example.md"])
        self.assertFalse(report["settlement_reviewed"])
        self.assertFalse(report["promotion_authorized"])
        self.assertFalse(report["cleanup_verified"])

    def test_settle_with_settlement_evidence(self):
        prep, evidence = self.run_to_settle()
        report = self.settle(prep, evidence, settlement=self.settlement(evidence))
        self.assertTrue(report["settlement_reviewed"])
        self.assertEqual(report["review"]["status"], "combined_evidence_review_required")
        self.assertFalse(report["review"]["promotion_authorized"])

    def test_settle_refuses_mismatched_inputs(self):
        prep, evidence = self.run_to_settle()
        with self.assertRaisesRegex(PipelineError, "retained pin"):
            self.settle(prep, evidence, record_sha256="f" * 64)
        other_pack = dict(self.pack, objective="Something else")
        with self.assertRaisesRegex(PipelineError, "pack differs"):
            self.settle(prep, evidence, pack=other_pack)
        other_draft = dict(prep["draft"], objective="Something else")
        with self.assertRaisesRegex(PipelineError, "draft differs"):
            self.settle(prep, evidence, draft=other_draft)
        with self.assertRaisesRegex(PipelineError, "private reference"):
            self.settle(prep, evidence, private_reference=dict(self.private, reviewer_id="someone-else"))
        with self.assertRaisesRegex(PipelineError, "frozen source"):
            self.settle(prep, evidence, baseline=dict(evidence["baseline"], **{"docs/example.md": b"moved\n"}))
        with self.assertRaisesRegex(PipelineError, "settlement evidence"):
            self.settle(prep, evidence, settlement={"session_raw": b"{}"})

    def test_settle_refuses_out_of_scope_and_stale_receipts(self):
        prep, evidence = self.run_to_settle(out_of_scope=True)
        with self.assertRaises(PackError):
            self.settle(prep, evidence)
        prep, evidence = self.run_to_settle()
        with self.assertRaisesRegex(PackError, "receipt byte pin"):
            self.settle(prep, dict(evidence, task_raw=evidence["task_raw"] + b" "))

    def test_settle_refuses_failed_cleanup_evidence(self):
        prep, evidence = self.run_to_settle()
        bad = self.settlement(evidence)
        session = json.loads(bad["session_raw"])
        session["cleanup_ok"] = False
        bad["session_raw"] = json.dumps(session).encode("utf-8")
        bad["session_pin"] = sha(bad["session_raw"])
        with self.assertRaises(ValueError):
            self.settle(prep, evidence, settlement=bad)


if __name__ == "__main__":
    unittest.main()
