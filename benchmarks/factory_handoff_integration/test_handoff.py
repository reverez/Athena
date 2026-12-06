"""Cross-PR integration of actual G1 and G2 modules in a disposable fixture."""
import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest

from factory.inventory import capture
from factory.scope_audit import Scope, ScopeError, audit, manifest_digest
from factory.spec_review import prepare_review
from factory.spec_submission import check_submission


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class HandoffIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp) / "source"
        self.root.mkdir()
        self.req = b"R1: Count words.\nR2: Reject bad input.\n"
        self.documents = {
            "spec.md": b"# Feature Specification: Word count\n- **FR-001**: Count words.\n- **FR-002**: Reject bad input.\n",
            "plan.md": b"# Plan\n## Summary\nImplement CLI.\n## Acceptance Commands\n- `python -B -m unittest`\n",
            "tasks.md": b"# Tasks\n## Phase 1: Build\n- [ ] T001 Implement src/count.py\n- [ ] T002 Test tests/test_count.py (depends on T001)\n",
        }
        self.prefix = "specs/word-count"
        for name, raw in self.documents.items():
            self.write(self.root, self.prefix + "/" + name, raw)
        self.write(self.root, "REQUIREMENTS.md", self.req)
        self.write(self.root, "src/count.py", b"def count(text): return 0\n")
        self.write(self.root, "README.md", b"Unchanged project documentation.\n")
        self.registration = {"requirements_sha256": sha(self.req), "source_ids": ["R1", "R2"],
                             "approved_commands": ["python -B -m unittest"],
                             "spec_prefix": self.prefix, "max_agent_turns": 12}
        self.coverage = {"R1": {"spec_ids": ["FR-001"], "task_ids": ["T001", "T002"]},
                         "R2": {"spec_ids": ["FR-002"], "task_ids": ["T002"]}}
        self.verifier = Path(self.temp) / "independent.py"
        self.verifier.write_bytes(b"# public test fixture, not a hidden checker\n")
        self.packet = prepare_review(requirements_bytes=self.req, documents=self.documents,
                                     registration=self.registration, coverage=self.coverage)
        self.before = capture(self.root)
        self.expected = {"packet_sha256": self.packet["packet_sha256"],
                         "draft_sha256": self.packet["draft_sha256"],
                         "inventory_sha256": self.before["inventory_sha256"],
                         "verifier_sha256": sha(self.verifier.read_bytes())}

    @staticmethod
    def write(root, relative, raw):
        p = root / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)

    def review(self, root):
        docs = {name: (root / self.prefix / name).read_bytes() for name in self.documents}
        return check_submission(requirements_bytes=(root / "REQUIREMENTS.md").read_bytes(),
                                documents=docs, registration=self.registration,
                                coverage=self.coverage, proposed_draft=self.packet["draft"],
                                verifier_bytes=self.verifier.read_bytes(),
                                capture=capture(root), expected=self.expected)

    def agents(self):
        return [s for s in self.packet["draft"]["steps"] if s["kind"] == "agent"]

    def test_real_capture_and_submission(self):
        result = self.review(self.root)
        self.assertEqual(result["status"], "review_required")
        self.assertFalse(result["submission_authorized"])
        self.assertEqual(self.before["inventory_sha256"],
                         manifest_digest(self.before["inventory"]))
        self.assertEqual(result["draft"], self.packet["draft"])

    def test_copy_baseline_matches_then_detects_drift(self):
        copied = Path(self.temp) / "workspace"
        shutil.copytree(self.root, copied)
        self.assertEqual(capture(copied)["inventory"], self.before["inventory"])
        self.review(copied)
        self.write(copied, "README.md", b"changed")
        with self.assertRaises(ValueError):
            self.review(copied)
        self.review(self.root)

    def test_document_and_verifier_drift(self):
        self.write(self.root, self.prefix + "/spec.md", self.documents["spec.md"] + b"\n")
        with self.assertRaises(ValueError):
            self.review(self.root)
        self.write(self.root, self.prefix + "/spec.md", self.documents["spec.md"])
        self.verifier.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.review(self.root)

    def test_actual_mapper_scope_and_sequential_changes(self):
        first, second = self.agents()
        self.assertEqual(first["allowed_files"], ["src/count.py"])
        self.assertEqual(second["allowed_files"], ["tests/test_count.py"])
        a = Scope.freeze(first["allowed_files"], self.before["inventory"])
        self.write(self.root, "src/count.py", b"def count(text): return len(text.split())\n")
        middle = capture(self.root)["inventory"]
        self.assertEqual(audit(a, self.before["inventory"], middle)["status"],
                         "net_changes_within_scope")
        b = Scope.freeze(second["allowed_files"], middle)
        self.write(self.root, "tests/test_count.py", b"# test fixture\n")
        after = capture(self.root)["inventory"]
        self.assertEqual(audit(b, middle, after)["status"], "net_changes_within_scope")
        # Scope baseline must be refreshed at each step, not frozen once for the entire build.
        with self.assertRaises(ScopeError):
            audit(a, middle, after)

    def test_scope_detects_protected_project_document_edit(self):
        first = self.agents()[0]
        scope = Scope.freeze(first["allowed_files"], self.before["inventory"])
        self.write(self.root, "src/count.py", b"updated")
        self.write(self.root, self.prefix + "/tasks.md", b"changed outside scope")
        report = audit(scope, self.before["inventory"], capture(self.root)["inventory"])
        self.assertEqual(report["status"], "scope_violation")
        self.assertIn(self.prefix + "/tasks.md", report["violations"])

    def test_scope_detects_deletion_and_unlisted_file(self):
        first = self.agents()[0]
        scope = Scope.freeze(first["allowed_files"], self.before["inventory"])
        (self.root / "README.md").unlink()
        self.write(self.root, "unexpected.py", b"extra")
        report = audit(scope, self.before["inventory"], capture(self.root)["inventory"])
        self.assertEqual(report["violations"], ["README.md", "unexpected.py"])


if __name__ == "__main__":
    unittest.main()
