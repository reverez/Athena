"""Trusted inventory controls for the step-scope audit; no filesystem writes."""
import hashlib
import unittest
from dataclasses import replace

from factory.scope_audit import Scope, ScopeError, audit, manifest_digest


def h(text):
    return hashlib.sha256(text.encode()).hexdigest()


class ScopeAuditTests(unittest.TestCase):
    def setUp(self):
        self.before = {"src/app.py": h("old"), "src/model.py": h("model"),
                       "tests/test_app.py": h("test"), ".git/config": h("metadata"),
                       ".hermeslab/spec_check.py": h("checker")}
        self.allowed = ["src/app.py", "src/new.py", "src/model.py"]
        self.scope = Scope.freeze(self.allowed, self.before)

    def test_allowed_add_modify_delete(self):
        after = {**self.before, "src/app.py": h("new"), "src/new.py": h("created")}
        del after["src/model.py"]
        report = audit(self.scope, self.before, after)
        self.assertEqual(report["status"], "net_changes_within_scope")
        self.assertTrue(report["review_required"])
        self.assertEqual(report["violations"], [])
        self.assertEqual([c["kind"] for c in report["changes"]], ["modified", "deleted", "added"])
        self.assertEqual(report["candidate_sha256"], manifest_digest(after))

    def test_unexpected_changes_including_deletion_and_metadata(self):
        after = {**self.before, "src/extra.py": h("unexpected"), ".git/config": h("modified")}
        del after["tests/test_app.py"]
        report = audit(self.scope, self.before, after)
        self.assertEqual(report["status"], "scope_violation")
        self.assertEqual(report["violations"], [".git/config", "src/extra.py", "tests/test_app.py"])
        self.assertFalse(any(c["allowed"] for c in report["changes"]))

    def test_explicit_test_scope_allowed(self):
        scope = Scope.freeze(["tests/test_app.py"], self.before)
        after = {**self.before, "tests/test_app.py": h("updated public test")}
        self.assertEqual(audit(scope, self.before, after)["violations"], [])

    def test_no_change_is_not_completion(self):
        result = audit(self.scope, self.before, self.before)
        self.assertEqual(result["changes"], [])
        self.assertTrue(result["review_required"])
        self.assertNotIn("accepted", result)

    def test_missing_empty_and_invalid_scopes(self):
        for files in (None, [], "src/app.py", [None], ["src/*"], ["src/app.py", "src/app.py"],
                      ["src/app.py", "SRC/app.py"], ["src"], [".git/config"],
                      [".hermeslab/spec_check.py"], ["../outside.py"], ["src\\app.py"],
                      ["C:/file.py"], ["src/NUL.txt"], ["src/file:stream"], ["src/trailing."],
                      ["src/./app.py"], ["src//app.py"]):
            with self.subTest(files=files), self.assertRaises(ScopeError):
                Scope.freeze(files, self.before)

    def test_alias_and_file_directory_conversions_refused(self):
        for after in ({**self.before, "SRC/extra.py": h("alias")},
                      {**self.before, "src/APP.py": h("alias")},
                      {**self.before, "src/app.py/nested": h("collision")}):
            with self.assertRaises(ScopeError):
                audit(self.scope, self.before, after)
        after = dict(self.before)
        after["src/APP.py"] = after.pop("src/app.py")
        with self.assertRaises(ScopeError):
            audit(self.scope, self.before, after)

    def test_invalid_inventory_and_stale_baseline(self):
        for inventory in ([], {"file.py": "bad"}, {"file.py": None},
                          {"../outside": h("bad")}, {"file.py": h("a"), "FILE.py": h("b")}):
            with self.assertRaises(ScopeError):
                manifest_digest(inventory)
        with self.assertRaisesRegex(ScopeError, "baseline changed"):
            audit(self.scope, {**self.before, "src/app.py": h("newer")}, self.before)
        with self.assertRaises(ScopeError):
            audit(replace(self.scope, files=("src/new.py", "src/app.py")), self.before, self.before)

    def test_deterministic_and_immutable_inputs(self):
        before = dict(self.before)
        after = {**before, "src/app.py": h("new")}
        scope = Scope.freeze(list(reversed(self.allowed)), dict(reversed(list(before.items()))))
        self.assertEqual(scope, self.scope)
        original_after = dict(after)
        self.assertEqual(audit(scope, before, after),
                         audit(scope, dict(reversed(list(before.items()))), dict(reversed(list(after.items())))))
        self.assertEqual(before, self.before)
        self.assertEqual(after, original_after)


if __name__ == "__main__":
    unittest.main()
