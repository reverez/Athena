"""Trusted offline two-subtask fixture and independent negative controls."""
import hashlib
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from contract import Refusal, Result, Subtask, Verdict, integrate, review, snapshot

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hermeslab.context import collect


def fixture():
    baseline = {"parser.py": b"def parse(s): return int(s)\n",
                "report.py": b"def format_total(n): return str(n)\n"}
    base = snapshot(baseline)
    tasks = [Subtask("parse", "parent", base, ("parser.py",), 1000),
             Subtask("report", "parent", base, ("report.py",), 1000)]
    results = [
        Result("parse", "parent", base, "completed", 200,
               {"parser.py": b"def parse(s): return sum(int(x) for x in s.split(','))\n"}),
        Result("report", "parent", base, "completed", 300,
               {"report.py": b"def format_total(n): return f'Total: {n}'\n"}),
    ]
    return baseline, tasks, results


def sha(b):
    return hashlib.sha256(b).hexdigest()


def trusted_fixture_evaluator(candidate):
    # Never execute arbitrary candidate code. These exact fixture bytes are
    # independently pinned by the test before compilation; this is not a sandbox.
    expected = {"parser.py": b"def parse(s): return sum(int(x) for x in s.split(','))\n",
                "report.py": b"def format_total(n): return f'Total: {n}'\n"}
    if candidate != expected:
        return False
    namespaces = {}
    for path in expected:
        ns = {}
        exec(compile(expected[path], path, "exec"), ns)
        namespaces[path] = ns
    parse = namespaces["parser.py"]["parse"]
    report = namespaces["report.py"]["format_total"]
    return (report(parse("1,2,3")) == "Total: 6"
            and report(parse("-5,2")) == "Total: -3")


class DelegationTests(unittest.TestCase):
    def test_two_subtasks_and_existing_context(self):
        base, tasks, rows = fixture()
        before = dict(base)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for p, content in base.items():
                (root / p).write_bytes(content)
            text, meta = collect(root, "two-module parser/report", contents_chars=1024)
            self.assertIn("parser.py", text)
            self.assertIn("report.py", text)
            self.assertEqual(meta["files"], 2)
            self.assertEqual(meta["contents_included"], 2)
        candidate, digest = integrate("parent", base, tasks, rows, budget_ms=500)
        self.assertEqual(base, before)
        self.assertEqual(digest, snapshot(candidate))
        self.assertTrue(trusted_fixture_evaluator(candidate))
        evaluator = sha(b"synthetic evaluator version")
        verdict = Verdict(digest, evaluator, sha(b"fixture pass"), True)
        self.assertEqual(review(candidate, verdict, pinned_evaluator=evaluator)["status"], "review_required")

    def test_overlapping_and_alias_scopes(self):
        base, tasks, rows = fixture()
        for scope in (("parser.py",), ("PARSER.PY",), ("parser.py/nested",)):
            with self.subTest(scope=scope), self.assertRaisesRegex(Refusal, "overlapping"):
                integrate("parent", base, [tasks[0], replace(tasks[1], writable=scope)], rows, budget_ms=1000)

    def test_stale_and_out_of_order(self):
        base, tasks, rows = fixture()
        for bad in ([replace(rows[0], base_sha256="0"*64), rows[1]], list(reversed(rows)), rows[:1]):
            with self.assertRaises(Refusal):
                integrate("parent", base, tasks, bad, budget_ms=1000)
        base["parser.py"] += b"# newer"
        with self.assertRaisesRegex(Refusal, "stale"):
            integrate("parent", base, tasks, rows, budget_ms=1000)

    def test_timeout_cancel_and_parent_budget(self):
        base, tasks, rows = fixture()
        for outcome in ("timeout", "cancelled", "failed"):
            with self.assertRaisesRegex(Refusal, "not completed"):
                integrate("parent", base, tasks, [replace(rows[0], outcome=outcome), rows[1]], budget_ms=1000)
        with self.assertRaisesRegex(Refusal, "child budget"):
            integrate("parent", base, tasks, [replace(rows[0], elapsed_ms=1001), rows[1]], budget_ms=2000)
        with self.assertRaisesRegex(Refusal, "parent budget"):
            integrate("parent", base, tasks, rows, budget_ms=499)

    def test_scope_and_path_refusals(self):
        base, tasks, rows = fixture()
        for path in ("report.py", "Parser.py", "../outside.py", "C:/bad.py", "foo\\bad.py",
                     "NUL.txt", "a/../b", "a.", "tests/test_x.py", ".git/config", "file:stream"):
            with self.subTest(path=path), self.assertRaises(Refusal):
                integrate("parent", base, tasks, [replace(rows[0], changes={path: b"x"}), rows[1]], budget_ms=1000)
        self.assertEqual(base, fixture()[0])

    def test_new_file_directory_collision(self):
        base, tasks, rows = fixture()
        task = replace(tasks[1], writable=("parser.py/new.py",))
        with self.assertRaises(Refusal):
            integrate("parent", base, [tasks[0], task],
                      [rows[0], replace(rows[1], changes={"parser.py/new.py": b"x"})], budget_ms=1000)
        # Collision against a baseline path not assigned to any child.
        task = replace(tasks[0], writable=("parser.py/new.py",))
        with self.assertRaisesRegex(Refusal, "file/directory"):
            integrate("parent", base, [task, tasks[1]],
                      [replace(rows[0], changes={"parser.py/new.py": b"x"}), rows[1]], budget_ms=1000)

    def test_verdict_binding_and_negative_control(self):
        base, tasks, rows = fixture()
        candidate, digest = integrate("parent", base, tasks, rows, budget_ms=1000)
        evaluator = sha(b"fixture evaluator")
        verdict = Verdict(digest, evaluator, sha(b"receipt"), True)
        for bad in (replace(verdict, all_passed=False), replace(verdict, all_passed=1),
                    replace(verdict, evaluator_sha256="0"*64), replace(verdict, receipt_sha256=""),
                    replace(verdict, candidate_sha256="0"*64)):
            with self.assertRaises(Refusal):
                review(candidate, bad, pinned_evaluator=evaluator)
        mutant = dict(candidate, **{"report.py": b"def format_total(n): return 'wrong'\n"})
        self.assertFalse(trusted_fixture_evaluator(mutant))
        with self.assertRaises(Refusal):
            review(mutant, verdict, pinned_evaluator=evaluator)

    def test_invalid_changes_and_no_mutation(self):
        base, tasks, rows = fixture()
        for changes in ({}, {"parser.py": "not bytes"}, {"parser.py": base["parser.py"]}):
            with self.assertRaises(Refusal):
                integrate("parent", base, tasks, [replace(rows[0], changes=changes), rows[1]], budget_ms=1000)
        self.assertEqual(base, fixture()[0])

    def test_add_and_delete_are_explicit(self):
        base, tasks, rows = fixture()
        t = replace(tasks[0], writable=("parser.py", "new.py"))
        r = replace(rows[0], changes={"parser.py": None, "new.py": b"x"})
        candidate, _ = integrate("parent", base, [t, tasks[1]], [r, rows[1]], budget_ms=1000)
        self.assertNotIn("parser.py", candidate)
        self.assertEqual(candidate["new.py"], b"x")
        with self.assertRaisesRegex(Refusal, "absent"):
            integrate("parent", base, [t, tasks[1]], [replace(r, changes={"new.py": None}), rows[1]], budget_ms=1000)


if __name__ == "__main__":
    unittest.main()
