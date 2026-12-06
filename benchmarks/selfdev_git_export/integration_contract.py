"""Pinned cross-PR source capture -> pack validation -> review-only draft.

Run only against a trusted, separately checked-out #104 revision in hosted CI.
No task creation, command execution from the draft, or real source export.
"""
import os
from pathlib import Path
import sys
import unittest

import test_export
from export import capture

ROOT = Path(__file__).resolve().parents[2]
DEPENDENCY = Path(os.environ["SELFDEV_TASKPACK_CHECKOUT"]).resolve()
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(DEPENDENCY / "benchmarks" / "selfdev_taskpack"))

from taskpack import PackError, SCHEMA, pack_digest, sha
from draft import build_reviewed_draft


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


if __name__ == "__main__":
    unittest.main()
