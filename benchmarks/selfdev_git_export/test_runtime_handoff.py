"""Actual runtime copy and snapshot compatibility on synthetic temp fixtures."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_export
from export import ExportError, sha256
from materialize import stage
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from runtime_handoff import review_staging, review_prepared_copy
from hermeslab import tasks


class RuntimeHandoffTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_export.GitExportTests("test_exact_allowlist_and_digest")
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.tmp = tempfile.TemporaryDirectory(prefix="athena-runtime-handoff-")
        self.addCleanup(self.tmp.cleanup)
        self.parent = Path(self.tmp.name).resolve()
        self.scratch = self.parent / "scratch"
        self.scratch.mkdir()
        self.state = self.parent / "fixture-tasks"
        self.state.mkdir()
        self.task_id = "t-20261206-000000-abcd"
        self.workspace = self.state / self.task_id / "workspace"
        self.baseline = self.state / self.task_id / "baseline"
        self.manifest = {"docs/example.md": sha256(b"original\n"),
                         "utils/helper.py": sha256(b"def f(): return 1\n")}
        self.prepare_source(self.fixture.commit)

    def prepare_source(self, commit):
        self.commit = commit
        self.exported = self.fixture.export(list(self.manifest), commit)
        self.pin = self.exported["receipt_sha256"]
        self.staged = stage(self.exported, self.scratch, expected_commit=commit,
                            expected_manifest=self.manifest, expected_receipt_sha256=self.pin)
        self.source = Path(self.staged["source_root"])

    def options(self):
        return dict(expected_root=self.source, expected_commit=self.commit,
                    expected_manifest=self.manifest, expected_receipt_sha256=self.pin)

    def copy(self):
        receipt = tasks.copy_source(self.source, self.workspace)
        # snapshot uses the actual native implementation, but the task directory
        # is patched to an isolated synthetic root; no task.json or runner.
        with patch.object(tasks, "TASKS", self.state):
            tasks.snapshot({"id": self.task_id, "workspace": str(self.workspace)})
        return receipt

    def review(self, **overrides):
        options = dict(**self.options(), workspace_root=self.workspace,
                       baseline_root=self.baseline)
        options.update(overrides)
        return review_prepared_copy(self.staged, **options)

    def test_native_copy_and_baseline_match(self):
        self.assertFalse(review_staging(self.staged, **self.options())["submission_authorized"])
        receipt = self.copy()
        self.assertEqual(receipt["skipped_large"], [])
        self.assertEqual(receipt["bytes"], sum(len(v) for v in self.exported["files"].values()))
        report = self.review()
        self.assertEqual(report["status"], "prepared_copy_review_required")
        self.assertFalse(report["publication_authorized"])
        self.assertFalse((self.workspace.parent / "task.json").exists())

    def test_actual_native_copy_omits_build_directory(self):
        self.fixture.put("build/approved.txt", b"approved fixture\n")
        self.fixture.run_git("add", "build/approved.txt")
        commit = self.fixture.commit_now()
        self.manifest["build/approved.txt"] = sha256(b"approved fixture\n")
        self.prepare_source(commit)
        with self.assertRaisesRegex(ExportError, "excluded by native"):
            review_staging(self.staged, **self.options())
        self.copy()
        self.assertFalse((self.workspace / "build/approved.txt").exists())
        with self.assertRaises(ExportError):
            self.review()

    def test_stage_changed_after_review_is_rejected(self):
        review_staging(self.staged, **self.options())
        self.copy()
        (self.source / "docs/example.md").write_bytes(b"later edit\n")
        with self.assertRaises(ExportError):
            self.review()

    def test_workspace_and_baseline_drift(self):
        self.copy()
        for root in (self.workspace, self.baseline):
            path = root / "docs/example.md"
            old = path.read_bytes()
            path.write_bytes(b"changed\n")
            with self.subTest(root=root), self.assertRaises(ExportError):
                self.review()
            path.write_bytes(old)
        (self.baseline / "unapproved.txt").write_bytes(b"extra")
        with self.assertRaises(ExportError):
            self.review()

    def test_empty_directory_and_overlap_rejected(self):
        self.copy()
        with self.assertRaisesRegex(ExportError, "overlap"):
            self.review(baseline_root=self.workspace)
        (self.workspace / "extra-directory").mkdir()
        with self.assertRaises(ExportError):
            self.review()

    def test_report_identity_mismatch(self):
        with self.assertRaises(ExportError):
            review_staging({**self.staged, "source_root": str(self.parent)}, **self.options())
        with self.assertRaises(ExportError):
            review_staging({**self.staged, "submission_authorized": True}, **self.options())


class CopyObjectFindingTests(unittest.TestCase):
    """Fresh-context review of #110: links and streams in the stage or the native copy (M1, M2, S4)."""
    setUp = RuntimeHandoffTests.setUp
    prepare_source = RuntimeHandoffTests.prepare_source
    options = RuntimeHandoffTests.options
    copy = RuntimeHandoffTests.copy
    review = RuntimeHandoffTests.review

    def test_hard_link_in_the_copy_is_refused(self):
        import os
        self.copy()
        os.link(self.workspace / "docs/example.md", self.parent / "outside-name.md")
        with self.assertRaises(ExportError):
            self.review()

    def test_junction_in_the_copy_is_refused(self):
        import _winapi
        import shutil
        self.copy()
        target = self.parent / "elsewhere-utils"
        shutil.copytree(self.workspace / "utils", target)
        shutil.rmtree(self.workspace / "utils")
        _winapi.CreateJunction(str(target), str(self.workspace / "utils"))
        self.addCleanup(lambda: (self.workspace / "utils").exists() and (self.workspace / "utils").rmdir())
        with self.assertRaises(ExportError):
            self.review()

    def test_alternate_data_streams_are_refused(self):
        # The native copy carries named streams along; neither the stage nor the copy may hold one.
        with open(str(self.source / "docs" / "example.md") + ":hidden", "wb") as stream:
            stream.write(b"HIDDEN PAYLOAD")
        with self.assertRaisesRegex(ExportError, "alternate data stream"):
            review_staging(self.staged, **self.options())
        self.copy()
        with open(str(self.workspace / "docs" / "example.md") + ":hidden", "rb") as stream:
            self.assertEqual(stream.read(), b"HIDDEN PAYLOAD")  # what the native copy does
        with self.assertRaisesRegex(ExportError, "alternate data stream"):
            self.review()

    def test_directory_stream_in_the_copy_is_refused(self):
        self.copy()
        with open(str(self.workspace / "utils") + ":dirhidden", "wb") as stream:
            stream.write(b"H")
        with self.assertRaisesRegex(ExportError, "alternate data stream"):
            self.review()


if __name__ == "__main__":
    unittest.main()
