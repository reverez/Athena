"""Offline reviewed requirements checks on trusted benchmark fixtures."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

with tempfile.TemporaryDirectory() as temp:
    os.environ["HERMESLAB_STATE"] = str(Path(temp) / "state")
    from hermeslab import paths, runner, tasks, workflows

    class VerificationTests(unittest.TestCase):
        def setUp(self):
            self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=temp)))
            self.assertTrue(paths.TASKS.is_relative_to(Path(temp)))

        def fixture(self, name):
            benchmark = PROJECT / "benchmarks" / "multifile" / name
            project = self.root / name
            shutil.copytree(benchmark / "fixture", project)
            shutil.copytree(benchmark / "reference", project, dirs_exist_ok=True)
            return project, benchmark / "hidden_test.py"

        def task(self, project, checker):
            acceptance = [{"kind": "command", "command": [sys.executable, "-B", "-m", "unittest", "-q"]}]
            steps = [workflows._s("verify", "Run visible tests", "verify"),
                     workflows._s("deliver", "Deliver patch", "deliver", ["verify"])]
            return tasks.create("Verify written requirements", "multi-file", steps, source=project,
                                acceptance=acceptance, verifier_script=checker)

        def test_parcel_ledger_historical_misses_fail_after_visible_pass(self):
            project, checker = self.fixture("parcel-ledger")
            parse = project / "ledger" / "parse.py"
            reference = parse.read_text(encoding="utf-8")
            variants = [
                (reference.replace(r"\s*([A-Za-z]+)", r"\s+([A-Za-z]+)"), "no space between number and unit"),
                (reference.replace("except ValueError as e:\n", "except ValueError as e:\n"
                                   "        if 'unknown unit' in str(e):\n"
                                   "            raise\n"), "unknown unit carries line number"),
            ]
            for candidate, missed in variants:
                with self.subTest(miss=missed):
                    self.assertNotEqual(candidate, reference)
                    parse.write_text(candidate, encoding="utf-8")
                    submitted = self.task(project, checker)
                    self.assertNotIn(str(checker), runner.criteria_text(submitted))
                    result = runner.run(submitted["id"], echo=lambda message: None)
                    folder = paths.TASKS / submitted["id"]
                    log = folder / "steps" / "independent-verify-1" / "independent.log"
                    self.assertEqual(result["status"], "needs-review")
                    self.assertEqual([s["status"] for s in result["steps"]], ["done", "failed", "pending"])
                    self.assertIn(f"FAIL {missed}", log.read_text(encoding="utf-8"))
                    self.assertEqual((folder / "workspace" / "ledger" / "parse.py").read_bytes(), parse.read_bytes())
                    self.assertFalse((folder / "deliverables" / "changes.patch").exists())
                    self.assertFalse(any((folder / "workspace").rglob("checks.py")))
                    self.assertNotIn(missed, str(result))

        def test_reference_candidates_pass_three_offline_fixtures(self):
            for name in ("parcel-ledger", "shift-roster", "sensor-refactor"):
                with self.subTest(fixture=name):
                    project, checker = self.fixture(name)
                    submitted = self.task(project, checker)
                    result = runner.run(submitted["id"], echo=lambda message: None)
                    self.assertEqual(result["status"], "done", result)
                    self.assertEqual(result["steps"][1]["result"]["sha256"], submitted["independent_check"]["sha256"])
                    self.assertTrue(result["steps"][1]["result"]["all_passed"])

        def test_dynamic_plan_never_routes_private_verification_to_correction(self):
            project, checker = self.fixture("parcel-ledger")
            steps = workflows.build("project", "Implement", [{"kind": "command", "command": "python -B -m unittest"}], True)
            submitted = tasks.create("Implement", "project", steps, source=project, verifier_script=checker)
            decompose = next(s for s in submitted["steps"] if s["kind"] == "decompose")
            runner.insert_plan(submitted, decompose, [{"kind": "agent", "title": "Implement", "instructions": "Edit"}])
            independent = next(s for s in submitted["steps"] if s.get("independent_check"))
            agent = next(s for s in submitted["steps"] if s["kind"] == "agent")
            self.assertFalse(independent.get("fixes"))
            agent.update(status="done", attempts=1)
            independent.update(status="failed", attempts=1, fixes=agent["id"], result={"reason": "private failure"})
            self.assertFalse(runner.on_failure(submitted, independent, lambda _: None))
            self.assertEqual(agent["status"], "done")
            self.assertNotIn("feedback", agent)
            self.assertEqual(submitted["status"], "needs-review")

        def test_verifier_rejects_different_copy_bytes(self):
            project, checker = self.fixture("parcel-ledger")
            submitted = self.task(project, checker)
            copy_source = tasks.copy_source
            def altered_copy(source, dest):
                result = copy_source(source, dest)
                with (dest / "ledger" / "parse.py").open("a", encoding="utf-8") as f:
                    f.write("\n# changed bytes\n")
                return result
            with patch.object(tasks, "copy_source", side_effect=altered_copy):
                result = runner.run(submitted["id"], echo=lambda _: None)
            self.assertEqual(result["status"], "needs-review")
            self.assertIn("differs from candidate bytes", result["steps"][1]["result"]["reason"])

        def test_candidate_drift_after_verification_blocks_delivery_and_apply(self):
            from hermeslab import __main__ as cli
            project, checker = self.fixture("parcel-ledger")
            submitted = self.task(project, checker)
            result = runner.run(submitted["id"], echo=lambda _: None)
            self.assertEqual(result["status"], "done")
            self.assertTrue(tasks.reviewed_candidate_matches(result))
            target = Path(result["workspace"]) / "ledger" / "parse.py"
            original = target.read_bytes()
            target.write_bytes(original + b"\n# post-verification edit\n")
            self.assertFalse(tasks.reviewed_candidate_matches(result))
            ok, proof = runner.do_deliver(result, result["steps"][-1], lambda _: None)
            self.assertFalse(ok)
            self.assertIn("changed after", proof["reason"])
            self.assertEqual(cli.cmd_apply(SimpleNamespace(id=result["id"], yes=True)), 1)
            self.assertEqual((project / "ledger" / "parse.py").read_bytes(), original)
            target.write_bytes(original)
            self.assertTrue(tasks.reviewed_candidate_matches(result))

        def test_verifier_is_held_out_of_the_task_tree(self):
            project, checker = self.fixture("parcel-ledger")
            submitted = self.task(project, checker)
            secret = Path(checker).read_bytes()
            task_tree = paths.TASKS / submitted["id"]
            pinned = tasks.verifier_path(submitted["id"])
            self.assertEqual(pinned.read_bytes(), secret)
            self.assertFalse(pinned.is_relative_to(task_tree))
            self.assertFalse(pinned.is_relative_to(Path(submitted["workspace"]).parent))
            for f in task_tree.rglob("*"):
                if f.is_file():
                    self.assertNotEqual(f.read_bytes(), secret, f"verifier copy reachable at {f}")

        def test_modified_pin_refuses_before_execution(self):
            project, checker = self.fixture("parcel-ledger")
            submitted = self.task(project, checker)
            folder = paths.TASKS / submitted["id"]
            tasks.verifier_path(submitted["id"]).write_text("raise AssertionError('changed')", encoding="utf-8")
            result = runner.run(submitted["id"], echo=lambda message: None)
            self.assertEqual(result["status"], "needs-review")
            proof = result["steps"][1]["result"]
            self.assertIn("pinned digest", proof["reason"])
            self.assertFalse(list(folder.rglob("independent.log")))

        def test_verifier_writes_only_into_disposable_copy(self):
            project, _ = self.fixture("parcel-ledger")
            checker = self.root / "trusted.py"
            checker.write_text("from pathlib import Path\nPath('scratch.txt').write_text('temporary')\n",
                               encoding="utf-8")
            submitted = self.task(project, checker)
            result = runner.run(submitted["id"], echo=lambda message: None)
            self.assertEqual(result["status"], "done")
            self.assertFalse((Path(submitted["workspace"]) / "scratch.txt").exists())

        FORGE = "import sys\nprint('PASS forged')\nsys.exit(0)\n"
        # Imports a module that is missing on Windows (as pathlib does on Python 3.14), then fails on purpose.
        CHECKER = ("try:\n    import pwd\nexcept ImportError:\n    pass\nimport decimal, json, pip\n"
                   "from ledger import totals_by_destination\n"
                   "assert hasattr(json, 'JSONDecoder') and hasattr(decimal, 'Decimal')\n"
                   "raise SystemExit('FAIL standard library loaded, candidate module imported')\n")

        def verify_with(self, files):
            self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=temp)))  # one fixture per case
            project, _ = self.fixture("parcel-ledger")
            for name, text in files.items():
                (project / name).parent.mkdir(parents=True, exist_ok=True)
                (project / name).write_text(text, encoding="utf-8")
            checker = self.root / "trusted.py"
            checker.write_text(self.CHECKER, encoding="utf-8")
            submitted = self.task(project, checker)
            result = runner.run(submitted["id"], echo=lambda message: None)
            log = paths.TASKS / submitted["id"] / "steps" / "independent-verify-1" / "independent.log"
            self.assertEqual([s["status"] for s in result["steps"]], ["done", "failed", "pending"], result)
            self.assertEqual(result["status"], "needs-review")
            return result["steps"][1]["result"], log

        def test_candidate_files_cannot_replace_the_verifiers_standard_library(self):
            # Candidate files named like standard library modules are refused before the verifier runs, including
            # names this platform does not ship (pwd), which the import path order alone would not protect.
            for files in ({"json.py": self.FORGE, "decimal.py": self.FORGE}, {"pwd.py": self.FORGE},
                          {"pwd/__init__.py": ""}, {"pwd/notes.txt": "a namespace folder"},
                          {"tomllib/__init__.py": ""}):
                with self.subTest(files=sorted(files)):
                    proof, log = self.verify_with(files)
                    self.assertIn("named like standard library modules", proof["reason"])
                    self.assertFalse(log.exists())

        def test_candidate_modules_stay_importable_after_the_standard_library(self):
            # With no standard library names the verifier runs: it imports the standard library, installed modules
            # and the candidate's own module, and its own failure decides. An installed module's name (pip, in the
            # interpreter's own site-packages, which -I keeps) is not refused, but the copy comes last on the import path, so the candidate file cannot replace it.
            for files in ({}, {"pip.py": self.FORGE}, {"email/notes.txt": "data folder"}):
                with self.subTest(files=sorted(files)):
                    proof, log = self.verify_with(files)
                    self.assertEqual(proof["reason"], "independent requirements need review")
                    text = log.read_text(encoding="utf-8")
                    self.assertIn("FAIL standard library loaded, candidate module imported", text)
                    self.assertNotIn("PASS forged", text)

        def test_rejects_verifier_inside_the_source(self):
            project, _ = self.fixture("parcel-ledger")
            verifier = project / "trusted.py"
            verifier.write_text("pass\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "outside the source project"):
                self.task(project, verifier)

    if __name__ == "__main__":
        unittest.main()
