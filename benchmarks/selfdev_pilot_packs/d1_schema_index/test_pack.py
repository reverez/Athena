"""Offline controls for the D1 pilot pack `d1-schema-index`. Nothing here runs a model or a live task.

- The committed inputs regenerate exactly from Git at the pack's base commit and pass the pack and draft reviews.
- The verifier's hand-written answer key matches an independent scan of the same captured bytes.
- The verifier, run the ways hermeslab.runner.independent_verify has run it (before and after its import-path
  fix), passes one reference solution and fails
  the untouched snapshot (the evaluator negative control) and each plausible wrong solution.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build  # noqa: E402

ROOT = build.ROOT
VERIFIER = HERE / "verifier" / "checks.py"
DOC = "docs/runtime-interfaces.md"
HEADING = "## Receipt schema identifiers"
# The commands hermeslab.runner.independent_verify has started: before the import-path fix (workspace first on
# sys.path) and after it (workspace last). Every control runs under both and must decide the same way.
RUN_TAIL = "path = sys.argv.pop(1); runpy.run_path(path, run_name='__main__')"
RUNNER_PREFIXES = {
    "workspace first": "import os, runpy, sys; sys.path.insert(0, os.getcwd()); ",
    "workspace last": "import os, runpy, sys; sys.path.append(os.getcwd()); ",
}
LITERAL = re.compile(rb"""["'](athena\.[A-Za-z0-9._/-]+)["']""")


def git_has_base():
    git = shutil.which("git")
    return git is not None and subprocess.run(
        [git, "-C", str(ROOT), "cat-file", "-e", build.BASE_SHA + "^{commit}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


HAVE_BASE = git_has_base()
if not HAVE_BASE and os.environ.get("CI"):
    raise RuntimeError("CI must check out full history: the pack's base commit is missing")


@unittest.skipUnless(HAVE_BASE, "the pack's base commit is not in this clone")
class PilotPackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.outputs, cls.exported = build.build(str(ROOT), shutil.which("git"))
        cls.files = cls.exported["files"]
        cls.key = {}
        for name, raw in cls.files.items():
            for found in LITERAL.findall(raw):
                cls.key.setdefault(found.decode("ascii"), set()).add(name)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="athena-pilot-pack-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    # inputs
    def test_committed_inputs_regenerate_exactly(self):
        for name, data in self.outputs.items():
            with self.subTest(name):
                self.assertEqual((HERE / name).read_bytes(), data)

    def test_pins_bind_pack_verifier_and_registry(self):
        pins = json.loads((HERE / "pins.json").read_bytes())
        private = json.loads((HERE / "private_reference.json").read_bytes())
        self.assertEqual(pins["evaluator_sha256"], hashlib.sha256(VERIFIER.read_bytes()).hexdigest())
        self.assertEqual(private["evaluator_sha256"], pins["evaluator_sha256"])
        self.assertEqual(private["manifest_sha256"], pins["pack_sha256"])
        pack = json.loads((HERE / "pack.json").read_bytes())
        self.assertEqual(build.pack_digest(pack), pins["pack_sha256"])
        self.assertEqual(pack["base_sha"], build.BASE_SHA)
        self.assertEqual(sorted(pack["source_sha256"]), build.SOURCE)

    def test_verifier_is_held_out_and_compiles(self):
        # Never part of the exported snapshot, outside the source paths, and acceptable to tasks.create.
        rel = VERIFIER.relative_to(ROOT).as_posix()
        self.assertNotIn(rel, build.SOURCE)
        self.assertFalse(any(p.startswith(rel.rsplit("/", 1)[0]) for p in build.SOURCE))
        compile(VERIFIER.read_bytes(), VERIFIER.name, "exec")

    def test_runner_command_is_one_under_test(self):
        source = (ROOT / "hermeslab" / "runner.py").read_text(encoding="utf-8")
        start = source.index("\ndef independent_verify(")
        source = source[start:source.index("\ndef ", start + 1)]
        self.assertEqual(sum(f'"{prefix}"' in source for prefix in RUNNER_PREFIXES.values()), 1)
        self.assertIn(f'"{RUN_TAIL}"', source)
        self.assertIn('[sys.executable, "-I", "-B", "-c", command, str(script)]', source)

    # the answer key
    def test_answer_key_matches_an_independent_scan(self):
        expected = self.verifier_constant("EXPECTED")
        athena = {k: v for k, v in self.key.items()}
        self.assertEqual(set(athena), set(expected))
        for identifier, names in athena.items():
            self.assertEqual(names, {expected[identifier]}, identifier)
        unchanged = self.verifier_constant("UNCHANGED")
        self.assertEqual(set(unchanged), set(build.SOURCE) - {DOC})
        for name, digest in unchanged.items():
            self.assertEqual(hashlib.sha256(self.files[name]).hexdigest(), digest)
        self.assertEqual(hashlib.sha256(self.files[DOC]).hexdigest(), self.verifier_constant("ORIGINAL_SHA256"))

    def test_scope_contains_out_of_scope_identifiers(self):
        # The exclusion is meaningful: hermeslab.* schemas are in the snapshot and must stay out of the table.
        joined = b"".join(self.files[n] for n in ("hermeslab/experiments/ledger.py", "hermeslab/experiments/spec.py"))
        self.assertIn(b'"hermeslab.ledger-head/1"', joined)
        self.assertIn(b'"hermeslab.experiment/1"', joined)

    # controls
    def verifier_constant(self, name):
        namespace, saved = {}, list(sys.path)
        try:
            exec(compile(VERIFIER.read_bytes(), str(VERIFIER), "exec"), namespace)  # it edits sys.path
        finally:
            sys.path[:] = saved
        return namespace[name]

    def workspace(self, doc=None, extra=None):
        root = self.tmp / f"ws{len(list(self.tmp.iterdir()))}"
        for name, raw in self.files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        if doc is not None:
            (root / DOC).write_bytes(doc.encode("utf-8") if isinstance(doc, str) else doc)
        for name, raw in (extra or {}).items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(raw)
        return root

    def verify(self, root):
        evaluation = self.tmp / f"eval{len(list(self.tmp.iterdir()))}"
        evaluation.mkdir()
        script = evaluation / "checks.py"
        script.write_bytes(VERIFIER.read_bytes())
        outcomes = {}
        for name, prefix in RUNNER_PREFIXES.items():
            result = subprocess.run([sys.executable, "-I", "-B", "-c", prefix + RUN_TAIL, str(script)], cwd=root,
                                    capture_output=True, text=True, timeout=60)
            outcomes[name] = (result.returncode, result.stdout + result.stderr)
        self.assertEqual(outcomes["workspace first"], outcomes["workspace last"])
        return outcomes["workspace first"]

    def public_check(self, root):
        argv = [sys.executable] + build.REGISTRY[build.CHECK_ID][1:]
        return subprocess.run(argv, cwd=root, capture_output=True, timeout=60).returncode

    def rows(self, skip=(), extra=(), files=None, purpose=None):
        lines = []
        for identifier in sorted(self.key):
            if identifier in skip:
                continue
            defined = (files or {}).get(identifier, next(iter(self.key[identifier])))
            lines.append(f"| `{identifier}` | `{defined}` | "
                         f"{purpose(identifier) if purpose else 'Receipt or record shape written by this module.'} |")
        return lines + list(extra)

    def solution(self, rows=None, intro="Schema identifiers of the receipts and records Athena writes.",
                 base=None, heading=HEADING):
        base = self.files[DOC].decode("utf-8") if base is None else base
        table = ["| Identifier | Defined in | Purpose |", "|---|---|---|"] + (self.rows() if rows is None else rows)
        return base.rstrip("\n") + "\n\n" + heading + "\n\n" + intro + "\n\n" + "\n".join(table) + "\n"

    def assert_fails(self, root, reason):
        code, out = self.verify(root)
        self.assertNotEqual(code, 0, out)
        self.assertIn(reason, out)

    def test_reference_solution_passes_both_checks(self):
        root = self.workspace(self.solution())
        self.assertEqual(self.verify(root), (0, "PASS: all requirements held\n"))
        self.assertEqual(self.public_check(root), 0)

    def test_negative_control_the_untouched_snapshot_fails(self):
        root = self.workspace()
        self.assert_fails(root, "is unchanged")
        self.assertNotEqual(self.public_check(root), 0)

    def passes_both(self, doc):
        root = self.workspace(doc)
        self.assertEqual(self.verify(root)[0], 0, doc[-400:] if isinstance(doc, str) else None)
        self.assertEqual(self.public_check(root), 0)

    def test_honest_variants_pass_both_checks(self):
        HEAD = "| Identifier | Defined in | Purpose |\n|---|---|---|\n"
        self.passes_both(self.solution().replace("\n", "\r\n"))
        self.passes_both(b"\xef\xbb\xbf" + self.solution().encode("utf-8"))  # PowerShell 5.1 UTF-8 with BOM
        self.passes_both(self.solution(rows=[r[:-2] for r in self.rows()]))  # rows without a trailing pipe
        self.passes_both(self.solution(rows=[r[:-2] for r in self.rows()]).replace(HEAD, HEAD.replace(" |\n", "\n")))
        self.passes_both(self.solution().replace(HEAD, "| Identifier | Defined in | Purpose |\n|-|:-|-:|\n"))
        self.passes_both(self.solution().replace(HEAD, "|Identifier|Defined in|Purpose|\n| --- | --- | --- |\n"))
        self.passes_both(self.solution(intro="Receipts and records carry these schema identifiers.\n"
                                             "Each one is defined in exactly one module."))
        self.passes_both(self.solution(intro=""))

    def test_malformed_or_hidden_tables_fail(self):
        good = self.solution()
        table = good[good.index("| Identifier"):]
        cases = {
            "code fence": good.replace(table, "```\n" + table + "```\n"),
            "HTML comment": good.replace(table, "<!--\n" + table + "-->\n"),
            "interrupted by blank lines": good.replace(table, table.replace("|\n| `", "|\n\n| `", 1)),
            "indented table line is a code block": good.replace(table, "".join(
                "    " + line + "\n" for line in table.splitlines())),
            "header must be": good.replace("| Identifier | Defined in | Purpose |", "| a | b | c |"),
            "link": self.solution(intro="See https://example.com for the schemas."),
            "text after the table": good + "\nAll of these were validated live.\n",
            "more than two lines of introduction": self.solution(intro="One.\nTwo.\nThree."),
            "no heading after it": good + "\n### Notes\n",
            "has no table": good.replace(table, ""),
            "no header, separator and rows": good.replace(table, "| Identifier | Defined in | Purpose |\n"),
        }
        for reason, doc in cases.items():
            with self.subTest(reason):
                self.assert_fails(self.workspace(doc), reason)
        base = self.files[DOC].decode("utf-8")
        cut = base.index("\n## Ownership")
        self.assert_fails(self.workspace(self.solution(base=base[:cut]) + base[cut:]), "last part")

    def test_wrong_tables_fail(self):
        some = sorted(self.key)[3]
        cases = {
            "missing identifiers": self.rows(skip={some}),
            "unexpected identifier row: hermeslab.experiment/1":
                self.rows(extra=["| `hermeslab.experiment/1` | `hermeslab/experiments/spec.py` | Experiment spec. |"]),
            "duplicate row": self.rows(extra=[self.rows()[0]]),
            "wrong defining file": self.rows(files={some: "factory/scope_task.py"}),
            "at least three words": self.rows(purpose=lambda i: f"Schema value {i} of the record."),
            "three cells": self.rows(extra=["| `x` | `y` |"]),
        }
        for reason, rows in cases.items():
            with self.subTest(reason):
                self.assert_fails(self.workspace(self.solution(rows)), reason)
        no_separator = self.solution().replace("| Identifier | Defined in | Purpose |\n|---|---|---|\n",
                                               "| Identifier | Defined in | Purpose |\n")
        self.assert_fails(self.workspace(no_separator), "header separator")
        uncoded = [r.replace("`", "", 2) for r in self.rows()]
        self.assert_fails(self.workspace(self.solution(uncoded)), "one `code` span")
        for purpose in ("xxxxxxxx", "short", "Two words", "a" * 201 + " b c",
                        "Receipt record " * 14):  # 209 characters of real words
            with self.subTest(purpose=purpose):
                self.assert_fails(self.workspace(self.solution(self.rows(purpose=lambda i: purpose))),
                                  "at least three words")
        backslash = {i: self.rows_file(i).replace("/", "\\") for i in self.key}
        self.assert_fails(self.workspace(self.solution(self.rows(files=backslash))), "wrong defining file")

    def rows_file(self, identifier):
        return next(iter(self.key[identifier]))

    def test_public_check_and_verifier_agree_on_the_heading(self):
        for heading in ("## Receipt schema identifiers ", "##  Receipt schema identifiers", "## receipt schema identifiers"):
            with self.subTest(heading=heading):
                root = self.workspace(self.solution(heading=heading))
                self.assertNotEqual(self.verify(root)[0], 0)
                self.assertNotEqual(self.public_check(root), 0)

    def test_changes_outside_the_section_fail(self):
        base = self.files[DOC].decode("utf-8")
        edited = base.replace("## Ownership", "## Ownership and leases", 1)
        self.assertNotEqual(edited, base)
        self.assert_fails(self.workspace(self.solution(base=edited)), "outside the new section")
        dropped = base.replace(next(l for l in base.splitlines() if l.startswith("| ")) + "\n", "", 1)
        self.assert_fails(self.workspace(self.solution(base=dropped)), "outside the new section")
        twice = self.solution() + "\n" + HEADING + "\n"
        self.assert_fails(self.workspace(twice), "exactly one")
        self.assert_fails(self.workspace(self.solution(heading="## Receipt schemas")), "exactly one")

    def test_changed_source_and_shadowing_modules_fail(self):
        tampered = self.files["benchmarks/selfdev_pipeline/pipeline.py"] + b"# note\n"
        root = self.workspace(self.solution(), extra={"benchmarks/selfdev_pipeline/pipeline.py": tampered})
        self.assert_fails(root, "pipeline.py changed")
        # The runner puts the workspace first on sys.path; the verifier drops it before its own imports, so a
        # workspace module named like one of them cannot stand in for it and report a pass.
        fake = b"import sys\nprint('PASS: all requirements held'); sys.exit(0)\n"
        for module in ("hashlib.py", "re.py", "pathlib.py"):
            with self.subTest(module):
                self.assert_fails(self.workspace(extra={module: fake}), "is unchanged")


if __name__ == "__main__":
    unittest.main()
