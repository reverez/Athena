import copy
import hashlib
import unittest

from factory.spec_review import prepare_review


def fixture():
    req = b"R1: Count words.\nR2: Report invalid input.\n"
    documents = {
        "spec.md": b"# Feature Specification: Word count\n\n- **FR-001**: Count words.\n- **FR-002**: Report invalid input.\n",
        "plan.md": b"# Plan\n\n## Summary\nImplement the CLI.\n\n## Acceptance Commands\n- `python -B -m unittest`\n",
        "tasks.md": b"# Tasks\n\n## Phase 1: Build\n- [ ] T001 Implement src/count.py\n- [ ] T002 Test tests/test_count.py (depends on T001)\n",
    }
    registration = {"requirements_sha256": hashlib.sha256(req).hexdigest(),
                    "source_ids": ["R1", "R2"], "approved_commands": ["python -B -m unittest"],
                    "spec_prefix": "specs/word-count", "max_agent_turns": 12}
    coverage = {"R1": {"spec_ids": ["FR-001"], "task_ids": ["T001", "T002"]},
                "R2": {"spec_ids": ["FR-002"], "task_ids": ["T002"]}}
    return dict(requirements_bytes=req, documents=documents,
                registration=registration, coverage=coverage)


class SpecReviewTests(unittest.TestCase):
    def test_actual_mapper_and_review_only(self):
        args = fixture()
        result = prepare_review(**args)
        self.assertEqual(result, prepare_review(**args))
        self.assertEqual(result["status"], "review_required")
        self.assertFalse(result["approved"])
        draft = result["draft"]
        self.assertEqual(draft["mode"], "supervised")
        agents = [s for s in draft["steps"] if s["kind"] == "agent"]
        self.assertEqual([s["id"] for s in agents], ["t001", "t002"])
        self.assertTrue(all(s["from_decompose"] for s in agents))
        self.assertIn("specs/word-count/spec.md", agents[0]["instructions"])
        self.assertEqual(agents[1]["depends_on"], ["t001"])
        self.assertEqual(len(result["packet_sha256"]), 64)

    def test_original_requirement_drift(self):
        args = fixture()
        args["requirements_bytes"] += b"changed"
        with self.assertRaises(ValueError):
            prepare_review(**args)

    def test_document_bytes_bind_even_for_same_parsed_text(self):
        args = fixture()
        a = prepare_review(**args)
        args["documents"]["spec.md"] += b"\n"
        b = prepare_review(**args)
        self.assertEqual(a["draft_sha256"], b["draft_sha256"])
        self.assertNotEqual(a["packet_sha256"], b["packet_sha256"])

    def test_missing_or_unknown_coverage(self):
        for action in ("missing", "unknown", "unlinked"):
            args = fixture()
            if action == "missing":
                del args["coverage"]["R2"]
            elif action == "unknown":
                args["coverage"]["R2"]["task_ids"] = ["T999"]
            else:
                args["coverage"]["R2"]["spec_ids"] = ["FR-001"]
            with self.subTest(action=action), self.assertRaises(ValueError):
                prepare_review(**args)

    def test_duplicate_or_empty_requirements(self):
        for suffix in (b"- **FR-001**: Duplicate.\n", b"- **FR-003**:\n"):
            args = fixture()
            args["documents"]["spec.md"] += suffix
            with self.assertRaises(ValueError):
                prepare_review(**args)

    def test_unauthorized_acceptance_command(self):
        args = fixture()
        args["documents"]["plan.md"] += b"- `python unreviewed.py`\n"
        with self.assertRaises(ValueError):
            prepare_review(**args)

    def test_completed_or_invalid_tasks(self):
        for new in (b"[x] T001", b"[ ] T002"):
            args = fixture()
            args["documents"]["tasks.md"] = args["documents"]["tasks.md"].replace(
                b"[ ] T001", new)
            with self.assertRaises(ValueError):
                prepare_review(**args)

    def test_mapper_dependency_gate_reused(self):
        args = fixture()
        args["documents"]["tasks.md"] = args["documents"]["tasks.md"].replace(
            b"depends on T001", b"depends on T999")
        with self.assertRaises(ValueError):
            prepare_review(**args)

    def test_placeholders_and_unresolved(self):
        for suffix in (b"\n[NEEDS CLARIFICATION: output]\n", b"\n[FEATURE NAME]\n"):
            args = fixture()
            args["documents"]["spec.md"] += suffix
            with self.assertRaises(ValueError):
                prepare_review(**args)

    def test_bounds_and_reserved_prefix(self):
        for prefix in ("../specs", "C:/specs", "specs/CON", "a//b"):
            args = fixture()
            args["registration"]["spec_prefix"] = prefix
            with self.assertRaises(ValueError):
                prepare_review(**args)
        args = fixture()
        args["documents"]["spec.md"] = b"x" * 131073
        with self.assertRaises(ValueError):
            prepare_review(**args)

    def test_coverage_order_normalized(self):
        args = fixture()
        a = prepare_review(**args)
        args["coverage"]["R1"]["task_ids"].reverse()
        b = prepare_review(**args)
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
