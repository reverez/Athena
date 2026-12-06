import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hermeslab import workflows
from draft import build_reviewed_draft
from taskpack import PackError, pack_digest
from test_taskpack import fixture, private_ref


def mapped(pack, files, **kwargs):
    registry = {"docs-links": ["python", "-B", "-m", "unittest"]}
    options = dict(expected_pack_sha256=pack_digest(pack),
                   allowed_source_paths=list(files),
                   allowed_writable_paths=pack["writable_paths"],
                   allowed_check_ids=pack["public_check_ids"],
                   private_reference=private_ref(pack), check_registry=registry,
                   expected_registry_sha256=pack_digest(registry), max_agent_turns=10)
    options.update(kwargs)
    return build_reviewed_draft(pack, files, **options)


class DraftTests(unittest.TestCase):
    def test_reuses_runtime_workflow_and_review_gate(self):
        pack, files = fixture()
        result = mapped(pack, files)
        self.assertFalse(result["submission_authorized"])
        d = result["draft"]
        self.assertEqual(d["mode"], "supervised")
        self.assertEqual(d["workflow"], "feature")
        self.assertEqual([s["kind"] for s in d["steps"]],
                         ["inspect", "agent", "verify", "deliver"])
        step = d["steps"][1]
        self.assertTrue(step["from_decompose"])
        self.assertEqual(step["allowed_files"], ["docs/example.md"])
        self.assertEqual(step["max_attempts"], 2)
        self.assertFalse(d["permissions"]["network"])
        self.assertFalse(d["permissions"]["apply_to_source"])
        self.assertEqual(result["draft_sha256"], pack_digest(d))
        self.assertNotIn("c"*64, str(result))

    def test_existing_private_verifier_insertion_shape(self):
        pack, files = fixture()
        draft = mapped(pack, files)["draft"]
        steps = workflows.with_independent_check(draft["steps"])
        self.assertEqual(steps[-2]["id"], "independent-verify")
        self.assertEqual(steps[-1]["depends_on"], ["independent-verify"])

    def test_stale_registry_and_pack(self):
        pack, files = fixture()
        with self.assertRaises(PackError):
            mapped(pack, files, expected_registry_sha256="a"*64)
        with self.assertRaises(PackError):
            mapped(pack, files, expected_pack_sha256="a"*64)
        with self.assertRaises(PackError):
            mapped(pack, files | {"extra.py": b"x"})

    def test_registry_exact_ids_and_argument_shape(self):
        pack, files = fixture()
        for registry in ({"other": ["python", "-B"]},
                         {"docs-links": "python -B"},
                         {"docs-links": ["cmd", "/c", "echo"]},
                         {"docs-links": ["python", "bad\narg"]}):
            with self.subTest(registry=registry), self.assertRaises(PackError):
                mapped(pack, files, check_registry=registry,
                       expected_registry_sha256=pack_digest(registry))

    def test_budget_and_no_mutation(self):
        pack, files = fixture()
        pack["budget"]["attempts"] = 1
        before = copy.deepcopy((pack, files))
        result = mapped(pack, files)
        self.assertEqual(result["draft"]["steps"][1]["max_attempts"], 1)
        self.assertEqual((pack, files), before)
        for bad in (True, 0, 15):
            with self.assertRaises(PackError):
                mapped(pack, files, max_agent_turns=bad)


if __name__ == "__main__":
    unittest.main()
