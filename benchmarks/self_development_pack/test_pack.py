import copy
import unittest

from pack import SCHEMA, digest, sha, validate


def fixture():
    files = {"src/utility.py": b"def total(xs): return sum(xs)\n",
             "tests/test_utility.py": b"# trusted public test fixture\n",
             "README.md": b"# trusted public context\n"}
    pack = {"schema": SCHEMA, "task_id": "utility-1", "issue": 15,
            "claim_id": "claim-1", "baseline_commit": "a" * 40, "lane": "D2",
            "objective": "Implement the reviewed utility change.",
            "files": {k: sha(v) for k, v in files.items()},
            "writable_paths": ["src/utility.py"],
            "public_checks": [["python", "-B", "-m", "unittest"]],
            "budget": {"attempts": 2, "wall_seconds": 2700,
                       "network": False, "apply_to_source": False},
            "stop_conditions": ["scope drift", "supervisor abort"]}
    return pack, files, reference(pack)


def reference(pack):
    return {"pack_sha256": digest(pack), "evaluator_sha256": sha(b"private verifier"),
            "reviewer_id": "reviewer-1"}


class PackTests(unittest.TestCase):
    def test_valid_pack_never_dispatches(self):
        p, f, r = fixture()
        before = copy.deepcopy((p, f, r))
        report = validate(p, f, r)
        self.assertEqual(report["status"], "consistent_pack_review_required")
        self.assertFalse(report["dispatch_authorized"])
        self.assertNotIn("evaluator_sha256", report)
        self.assertEqual((p, f, r), before)

    def test_missing_extra_and_changed_bytes(self):
        p, f, r = fixture()
        for changed in ({k: v for k, v in f.items() if k != "README.md"},
                        f | {"extra.py": b"x"}, f | {"README.md": b"changed"}):
            self.assertEqual(validate(p, changed, r)["status"], "blocked")

    def test_private_reference_separate(self):
        p, f, r = fixture()
        p["private_reference"] = r
        self.assertEqual(validate(p, f, r)["status"], "blocked")
        p, f, r = fixture()
        p["objective"] = "different objective"
        self.assertIn("invalid_private_reference", validate(p, f, r)["errors"])

    def test_sensitive_or_unsafe_paths(self):
        for path in ("models/weights.py", "state/task.json", "src/.env",
                     "src/../file.py", "src/NUL.py", "src/hidden_check.py",
                     "src/credential.txt", "hermeslab/runner.py", "SRC/UTILITY.PY",
                     "src/test.py/other.py", "src/utility.py:stream"):
            p, f, _ = fixture()
            if path == "src/test.py/other.py":
                # Add ancestor to trigger file/directory collision.
                f["src/test.py"] = b"x"
                p["files"]["src/test.py"] = sha(b"x")
            f[path] = b"x"
            p["files"][path] = sha(b"x")
            self.assertEqual(validate(p, f, reference(p))["status"], "blocked", path)

    def test_public_tests_and_other_paths_not_writable(self):
        for writable in (["tests/test_utility.py"], ["src/missing.py"],
                         ["src/utility.py", "README.md", "tests/test_utility.py"],
                         ["SRC/utility.py"]):
            p, f, _ = fixture()
            p["writable_paths"] = writable
            self.assertIn("invalid_writable_scope", validate(p, f, reference(p))["errors"])

    def test_invalid_lanes_and_budgets(self):
        for changes in ({"attempts": 3}, {"wall_seconds": 2701}, {"attempts": True},
                        {"network": True}, {"apply_to_source": True}):
            p, f, _ = fixture()
            p["budget"].update(changes)
            self.assertIn("invalid_declared_budget", validate(p, f, reference(p))["errors"])
        p, f, _ = fixture()
        p["lane"] = "D5"
        self.assertIn("unsupported_lane", validate(p, f, reference(p))["errors"])

    def test_binary_or_oversized_source(self):
        for value in (b"\xff", b"a\x00b", b"x" * (256 * 1024 + 1)):
            p, f, _ = fixture()
            f["README.md"] = value
            p["files"]["README.md"] = sha(value)
            self.assertEqual(validate(p, f, reference(p))["status"], "blocked")

    def test_malformed_checks_and_pins(self):
        p, f, _ = fixture()
        p["public_checks"] = ["python"]
        self.assertIn("invalid_public_check_declarations", validate(p, f, reference(p))["errors"])
        p, f, r = fixture()
        r["evaluator_sha256"] = "not-a-pin"
        self.assertIn("invalid_private_reference", validate(p, f, r)["errors"])


if __name__ == "__main__":
    unittest.main()
