"""Exercise Spec Kit task submission and its existing approval gate without inference."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[2]
FIXTURE = PROJECT / "factory" / "fixtures" / "speckit-wordfreq"


class SpecKitSubmissionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "project"
        self.feature = self.source / "specs" / "001 word frequencies"
        shutil.copytree(FIXTURE, self.feature)
        self.state = self.root / "state"

    def submit(self, *args):
        return subprocess.run([sys.executable, "-B", "-m", "hermeslab", "task", "submit", *args],
                              cwd=PROJECT, env={**os.environ, "HERMESLAB_STATE": str(self.state), "PYTHONUTF8": "1"},
                              text=True, capture_output=True, timeout=30)

    def task(self):
        receipt, = self.state.glob("tasks/*/task.json")
        return json.loads(receipt.read_text(encoding="utf-8"))

    def test_queues_nested_feature_with_acceptance_and_source_copy(self):
        run = self.submit("--draft", str(self.feature), "--source", str(self.source))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        task = self.task()
        self.assertEqual((task["status"], task["workflow"], task["mode"]), ("queued", "project", "supervised"))
        self.assertTrue(task["criteria"] and task["acceptance"])
        self.assertFalse(any(step.get("self_check") for step in task["steps"]))
        first_agent = next(step for step in task["steps"] if step["kind"] == "agent")
        relative = "specs/001 word frequencies/spec.md"
        self.assertIn(relative, first_agent["instructions"])
        self.assertTrue((Path(task["workspace"]) / relative).is_file())

    def test_run_stops_at_decomposition_gate_before_any_agent(self):
        run = self.submit("--draft", str(self.feature), "--source", str(self.source), "--run")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        task = self.task()
        self.assertEqual(task["status"], "awaiting-approval")
        self.assertEqual(task["awaiting_gate"], "decomposition")
        self.assertTrue(all(step["attempts"] == 0 for step in task["steps"] if step["kind"] == "agent"))
        self.assertFalse((self.state / "session.json").exists())

    def test_rejects_external_features_and_autonomous_import(self):
        for args in (("--source", str(self.root / "outside")),
                     ("--source", str(self.source), "--mode", "autonomous")):
            with self.subTest(args=args):
                run = self.submit("--draft", str(self.feature), *args)
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(list(self.state.glob("tasks/*/task.json")), [])

    def test_existing_objective_submission(self):
        run = self.submit("--workflow", "doc", "--objective", "Describe this fixture")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(self.task()["objective"], "Describe this fixture")

    def test_draft_with_reviewed_verifier_uses_the_independent_gate(self):
        verifier = self.root / "verify.py"
        verifier.write_text("assert True\n", encoding="utf-8")
        run = self.submit("--draft", str(self.feature), "--source", str(self.source),
                          "--verification-script", str(verifier))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        task = self.task()
        self.assertEqual(task["steps"][-1]["depends_on"], ["independent-verify"])
        self.assertFalse(any(step.get("self_check") for step in task["steps"]))
        self.assertEqual(len(task["independent_check"]["sha256"]), 64)
        held = self.state.parent / (self.state.name + "-held-out") / task["id"] / "checks.py"
        self.assertEqual(held.read_bytes(), verifier.read_bytes())
        self.assertFalse((self.state / "tasks" / task["id"] / "verifier").exists())

    def test_objective_self_check_is_opt_in(self):
        args = ("--workflow", "feature", "--objective", "Implement", "--source", str(self.source))
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                run = self.submit(*args, *(("--self-check",) if enabled else ()))
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                steps = self.task()["steps"]
                checks = [step for step in steps if step.get("self_check")]
                self.assertEqual(len(checks), int(enabled))
                if enabled:
                    self.assertEqual(checks[0]["max_attempts"], 1)
                shutil.rmtree(self.state)

    def test_draft_self_check_is_opt_in_and_bounded(self):
        run = self.submit("--draft", str(self.feature), "--source", str(self.source), "--self-check")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        check, = [step for step in self.task()["steps"] if step.get("self_check")]
        self.assertEqual(check["max_attempts"], 1)

    def test_refuses_conflicting_verification_modes(self):
        verifier = self.root / "verify.py"
        verifier.write_text("assert True\n", encoding="utf-8")
        run = self.submit("--draft", str(self.feature), "--source", str(self.source),
                          "--self-check", "--verification-script", str(verifier))
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(list(self.state.glob("tasks/*/task.json")), [])
