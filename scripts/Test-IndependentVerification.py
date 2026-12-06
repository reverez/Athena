"""Offline reviewed requirements checks on trusted benchmark fixtures."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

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

        def test_modified_pin_refuses_before_execution(self):
            project, checker = self.fixture("parcel-ledger")
            submitted = self.task(project, checker)
            folder = paths.TASKS / submitted["id"]
            (folder / "verifier" / "checks.py").write_text("raise AssertionError('changed')", encoding="utf-8")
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

        def test_rejects_verifier_inside_the_source(self):
            project, _ = self.fixture("parcel-ledger")
            verifier = project / "trusted.py"
            verifier.write_text("pass\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "outside the source project"):
                self.task(project, verifier)

    if __name__ == "__main__":
        unittest.main()
