"""Synthetic staging tests only, using isolated temporary Git and scratch fixtures."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_export
from export import ExportError, sha256
from materialize import digest, stage


class StagingTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_export.GitExportTests("test_exact_allowlist_and_digest")
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.scratch = tempfile.TemporaryDirectory(prefix="athena-stage-test-")
        self.addCleanup(self.scratch.cleanup)
        self.parent = Path(self.scratch.name).resolve()
        self.manifest = {"docs/example.md": sha256(b"original\n"),
                         "utils/helper.py": sha256(b"def f(): return 1\n")}
        self.exported = self.fixture.export(list(self.manifest))
        self.pin = self.exported["receipt_sha256"]

    def stage(self, exported=None, **kwargs):
        options = dict(expected_commit=self.fixture.commit, expected_manifest=self.manifest,
                       expected_receipt_sha256=self.pin)
        options.update(kwargs)
        return stage(self.exported if exported is None else exported, self.parent, **options)

    def test_exact_source_only_staging(self):
        out = self.stage()
        self.assertFalse(out["submission_authorized"])
        self.assertEqual(out["status"], "staged_review_required")
        root = Path(out["source_root"])
        self.assertEqual(root.parent, self.parent)
        self.assertEqual(out["source_sha256"], self.manifest)
        self.assertEqual((root / "docs/example.md").read_bytes(), b"original\n")
        self.assertEqual(sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()),
                         sorted(self.manifest))
        self.assertFalse((root / ".git").exists())
        self.assertFalse((root / "state").exists())

    def test_existing_directory_never_reused(self):
        first = self.stage()
        old = Path(first["source_root"])
        (old / "docs/example.md").write_bytes(b"candidate edit\n")
        second = self.stage()
        self.assertNotEqual(first["source_root"], second["source_root"])
        self.assertEqual((old / "docs/example.md").read_bytes(), b"candidate edit\n")
        self.assertEqual((Path(second["source_root"]) / "docs/example.md").read_bytes(), b"original\n")

    def test_byte_tampering_rejected_before_creation(self):
        modified = copy.deepcopy(self.exported)
        modified["files"]["docs/example.md"] = b"tampered"
        with self.assertRaises(ExportError):
            self.stage(modified)
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_mismatched_external_pins_rejected_before_creation(self):
        for kwargs in ({"expected_commit": "0"*40}, {"expected_receipt_sha256": "0"*64},
                       {"expected_manifest": {"docs/example.md": "0"*64}}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ExportError):
                self.stage(**kwargs)
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_rehashed_receipt_with_wrong_metadata_refused(self):
        modified = copy.deepcopy(self.exported)
        modified["receipt"]["files"][0]["mode"] = "120000"
        modified["receipt_sha256"] = digest(modified["receipt"])
        with self.assertRaises(ExportError):
            self.stage(modified, expected_receipt_sha256=modified["receipt_sha256"])
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_post_write_inventory_failure_leaves_unapproved_stage(self):
        with patch("materialize.inventory", return_value=({}, [])):
            with self.assertRaises(ExportError):
                self.stage()
        roots = list(self.parent.iterdir())
        self.assertEqual(len(roots), 1)
        self.assertTrue((roots[0] / "docs/example.md").exists())

    def test_relative_parent_rejected(self):
        with self.assertRaises(ExportError):
            stage(self.exported, Path("relative"), expected_commit=self.fixture.commit,
                  expected_manifest=self.manifest, expected_receipt_sha256=self.pin)


if __name__ == "__main__":
    unittest.main()
