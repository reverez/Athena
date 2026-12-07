"""Synthetic task-pack fixtures only; no filesystem, Git or task execution."""
import copy
import unittest
from taskpack import PackError, SCHEMA, pack_digest, review_task_pack, sha


def fixture():
    files = {"docs/example.md": b"Example\n", "utils/helper.py": b"def f(): return 1\n"}
    pack = {"schema": SCHEMA, "issue": 42, "milestone": "m1", "claim": "fixture-owner",
            "base_sha": "a"*40, "stable_sha": "b"*40, "lane": "D1",
            "objective": "Clarify the example documentation", "exclusions": ["No code changes"],
            "source_sha256": {k: sha(v) for k, v in files.items()},
            "writable_paths": ["docs/example.md"], "public_check_ids": ["docs-links"],
            "budget": {"target_minutes": 30, "hard_minutes": 45, "attempts": 2, "attended": True, "network": False, "apply_to_source": False}}
    return pack, files


def private_ref(pack):
    return {"manifest_sha256": pack_digest(pack), "evaluator_sha256": "c"*64,
            "reviewer_id": "reviewer"}


def review(pack, files, **kwargs):
    options = {"expected_pack_sha256": pack_digest(pack), "allowed_source_paths": list(files),
               "allowed_writable_paths": ["docs/example.md"], "allowed_check_ids": ["docs-links"],
               "private_reference": private_ref(pack)}
    options.update(kwargs)
    return review_task_pack(pack, files, **options)


class PackTests(unittest.TestCase):
    def test_review_only_and_private_pin_omitted(self):
        pack, files = fixture()
        result = review(pack, files)
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["source_file_count"], 2)
        self.assertNotIn("private_evaluator_sha256", result["candidate_brief"])
        self.assertNotIn("c"*64, str(result["candidate_brief"]))
        self.assertEqual(result["candidate_brief"]["writable_paths"], ["docs/example.md"])

    def test_stale_manifest_and_modified_bytes(self):
        pack, files = fixture()
        pin = pack_digest(pack)
        changed = {**pack, "objective": "Changed objective"}
        with self.assertRaises(PackError):
            review(changed, files, expected_pack_sha256=pin)
        with self.assertRaises(PackError):
            review(pack, {**files, "docs/example.md": b"Changed"})

    def test_missing_and_extra_source(self):
        pack, files = fixture()
        for changed in ({"docs/example.md": files["docs/example.md"]},
                        {**files, "docs/extra.md": b"extra"}):
            with self.subTest(changed=changed), self.assertRaises(PackError):
                review(pack, changed, allowed_source_paths=list(files))

    def test_bad_paths_even_with_external_approval(self):
        for name in ("../a.py", "C:/a.py", "docs\\a.py", "docs/AUX.txt", "docs/a.md.",
                     "docs/.env", "state/a.txt", "docs/id_rsa", "docs/a.pem", "docs/a.db",
                     "docs/a:stream", "docs/a//b.py"):
            pack, files = fixture()
            files[name] = b"x"
            pack["source_sha256"][name] = sha(b"x")
            with self.subTest(name=name), self.assertRaises(PackError):
                review(pack, files)

    def test_case_alias_and_prefix_collision(self):
        for name in ("DOCS/EXAMPLE.MD", "docs/example.md/sub.txt"):
            pack, files = fixture()
            files[name] = b"x"
            pack["source_sha256"][name] = sha(b"x")
            with self.subTest(name=name), self.assertRaises(PackError):
                review(pack, files)

    def test_size_and_binary_controls(self):
        for value in (b"x"*262145, b"\xff", b"abc\x00def"):
            pack, files = fixture()
            files["docs/example.md"] = value
            pack["source_sha256"]["docs/example.md"] = sha(value)
            with self.subTest(length=len(value)), self.assertRaises(PackError):
                review(pack, files)

    def test_lane_and_budget_controls(self):
        pack, files = fixture()
        for patch in ({"hard_minutes": 46}, {"target_minutes": 31}, {"attempts": 3},
                      {"attended": False}, {"attempts": True}, {"target_minutes": 0}):
            changed = copy.deepcopy(pack)
            changed["budget"].update(patch)
            with self.subTest(patch=patch), self.assertRaises(PackError):
                review(changed, files)
        with self.assertRaises(PackError):
            review({**pack, "lane": "D5"}, files)

    def test_d2_only_for_scoped_utility(self):
        pack, files = fixture()
        changed = {**pack, "lane": "D2", "writable_paths": ["utils/helper.py"]}
        self.assertFalse(review(changed, files, allowed_writable_paths=["utils/helper.py"])["execution_authorized"])
        with self.assertRaises(PackError):
            review({**changed, "lane": "D1"}, files, allowed_writable_paths=["utils/helper.py"])

    def test_protected_and_check_files_not_writable(self):
        for name in ("hermeslab/lease.py", "scripts/release.py", "utils/test_helper.py",
                     "tests/hidden.py", "config/profile.py"):
            pack, files = fixture()
            files[name] = b"x"
            pack["source_sha256"][name] = sha(b"x")
            pack.update(lane="D2", writable_paths=[name])
            with self.subTest(name=name), self.assertRaises(PackError):
                review(pack, files, allowed_writable_paths=[name])

    def test_check_allowlist_no_arbitrary_command(self):
        pack, files = fixture()
        with self.assertRaises(PackError):
            review({**pack, "public_check_ids": ["other"]}, files)
        with self.assertRaises(PackError):
            review({**pack, "public_check_ids": ["python -c print(1)"]}, files,
                   allowed_check_ids=["python -c print(1)"])

    def test_separate_private_reference_and_rebinding(self):
        pack, files = fixture()
        ref = private_ref(pack)
        self.assertNotIn("private_evaluator_sha256", pack)
        self.assertNotIn("c"*64, str(review(pack, files)))
        changed = {**pack, "objective": "Changed"}
        with self.assertRaises(PackError):
            review(changed, files, private_reference=ref)
        with self.assertRaises(PackError):
            review({**pack, "private_evaluator_sha256": "c"*64}, files)

    def test_no_network_or_apply_and_extra_sensitive_patterns(self):
        pack, files = fixture()
        for key in ("network", "apply_to_source"):
            changed = copy.deepcopy(pack)
            changed["budget"][key] = True
            with self.assertRaises(PackError):
                review(changed, files)
        for path in ("docs/hidden_check.py", "docs/access_token.txt", "docs/unreviewed.exe"):
            pack, files = fixture()
            files[path] = b"x"
            pack["source_sha256"][path] = sha(b"x")
            with self.assertRaises(PackError):
                review(pack, files)

    def test_independent_source_and_write_allowlists(self):
        pack, files = fixture()
        with self.assertRaises(PackError):
            review(pack, files, allowed_source_paths=["docs/example.md"])
        with self.assertRaises(PackError):
            review(pack, files, allowed_writable_paths=["utils/helper.py"])
        with self.assertRaises(PackError):
            review(pack, files, private_reference={**private_ref(pack), "evaluator_sha256": ""})


class CaseDirectoryTests(unittest.TestCase):
    def test_case_variant_directories_are_refused(self):
        from taskpack import paths
        self.assertEqual(paths(["docs/a.md", "docs/b.md"], "source"), {"docs/a.md", "docs/b.md"})
        with self.assertRaisesRegex(PackError, "case-aliased directory in source"):
            paths(["Docs/a.md", "docs/b.md"], "source")


if __name__ == "__main__":
    unittest.main()
