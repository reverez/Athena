"""Pilot preparation, held-out package integrity and the read-only scorecard (offline, fast).

The slow end-to-end validation (reference passes, every mutant fails, runtime gate) is
benchmarks/factory-pilot/validate.py; it is not run here to keep the portable suite quick.
"""
import ast
import contextlib
import io
import json
import tempfile
from pathlib import Path

from factory import __main__ as cli
from factory import contract, pilot
from factory.tests import NoNetwork

STOCKROOM = pilot.PILOTS / "stockroom"


def t(seconds):
    return f"2026-12-06T10:{seconds // 60:02d}:{seconds % 60:02d}+00:00"


class Package(NoNetwork):
    def setUp(self):
        super().setUp()
        self.meta = json.loads((STOCKROOM / "pilot.json").read_text(encoding="utf-8"))

    def test_metadata_points_at_real_files(self):
        for public in self.meta["public_files"]:
            self.assertTrue((STOCKROOM / public).is_file(), public)
        for held in self.meta["held_out"]["never_copied"]:
            self.assertTrue((STOCKROOM / held).exists(), held)
        self.assertEqual(len(self.meta["lifecycle"]), 10)

    def test_checker_is_standalone_standard_library(self):
        tree = ast.parse((STOCKROOM / "acceptance" / "checks.py").read_text(encoding="utf-8"))
        imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        import sys
        self.assertTrue(imported <= set(sys.stdlib_module_names), imported - set(sys.stdlib_module_names))
        checks = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)
                  and any(isinstance(d, ast.Name) and d.id == "check" for d in n.decorator_list)]
        self.assertEqual(len(checks), len(set(checks)))
        self.assertGreaterEqual(len(checks), 25)

    def test_mutants_apply_exactly_once(self):
        mutants = json.loads((STOCKROOM / "reference-mutants.json").read_text(encoding="utf-8"))["mutants"]
        self.assertGreaterEqual(len(mutants), 5)
        for m in mutants:
            text = (STOCKROOM / "reference" / m["file"]).read_text(encoding="utf-8")
            self.assertEqual(text.count(m["old"]), 1, m["id"])
            self.assertNotEqual(m["old"], m["new"])

    def test_requirements_are_complete_enough_to_decide_checks(self):
        text = (STOCKROOM / "REQUIREMENTS.md").read_text(encoding="utf-8")
        for command in ("add", "receive", "issue", "move", "count", "list", "low", "import-receipts", "history"):
            self.assertIn(f"### `{command}", text)
        self.assertIn("zipapp", text)
        self.assertNotIn("NEEDS CLARIFICATION", text)


class Prepare(NoNetwork):
    def check_docs(self, project, folder):
        import subprocess
        import sys
        r = subprocess.run([sys.executable, "-I", "-B", "specs/_templates/check_docs.py", folder], cwd=project,
                           capture_output=True, text=True, timeout=60)
        return r.returncode

    def test_prepare_copies_only_public_files(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "stockroom-pilot"
            written = pilot.prepare("stockroom", dest)
            names = sorted(p.relative_to(dest).as_posix() for p in written)
            self.assertIn("REQUIREMENTS.md", names)
            self.assertIn("stockroom/cli.py", names)
            self.assertEqual([n for n in names if n.startswith("specs/")],
                             ["specs/_templates/check_docs.py", "specs/_templates/plan.md",
                              "specs/_templates/spec.md", "specs/_templates/tasks.md"])
            self.assertEqual(self.check_docs(dest, "specs/_templates"), 1)  # blank templates are not filled in
            spec = dest / "specs" / "001-x"
            spec.mkdir()
            fixture = Path(__file__).resolve().parents[1] / "fixtures" / "speckit-wordfreq"
            for n in ("spec.md", "plan.md", "tasks.md"):
                (spec / n).write_text((fixture / n).read_text(encoding="utf-8"), encoding="utf-8")
            self.assertEqual(self.check_docs(dest, "specs/001-x"), 1)  # wordfreq has only 4 FR items
            (spec / "spec.md").write_text((spec / "spec.md").read_text(encoding="utf-8")
                                          + "- **FR-005**: MUST also work.\n", encoding="utf-8")
            self.assertEqual(self.check_docs(dest, "specs/001-x"), 0)
            self.assertFalse(any(n.startswith(("acceptance", "reference")) or n.endswith("pilot.json")
                                 for n in names))
            self.assertEqual((dest / "REQUIREMENTS.md").read_bytes(), (STOCKROOM / "REQUIREMENTS.md").read_bytes())
            all_text = "".join(p.read_text(encoding="utf-8") for p in dest.rglob("*") if p.is_file())
            self.assertNotIn("checks passed", all_text)

    def test_prepare_refuses_inside_repository_and_unknown_pilot(self):
        with self.assertRaisesRegex(pilot.PilotError, "outside the Athena repository"):
            pilot.prepare("stockroom", pilot.PILOTS.parents[1] / "scratch-pilot")
        self.assertFalse((pilot.PILOTS.parents[1] / "scratch-pilot").exists())
        with tempfile.TemporaryDirectory() as d, self.assertRaises(pilot.PilotError):
            pilot.prepare("no-such-pilot", Path(d) / "x")


class Scorecard(NoNetwork):
    def make_task(self, folder, independent=True, passed=True, status="done"):
        steps = [contract.step("inspect", "I", "inspect"),
                 contract.step("t001", "Build", "agent", ["inspect"], instructions="x"),
                 contract.step("verify", "V", "verify", ["t001"], fixes="t001")]
        if independent:
            steps.append(contract.step("independent-verify", "R", "verify", ["verify"], independent_check=True))
        steps.append(contract.step("deliver", "D", "deliver", [steps[-1]["id"]]))
        for s in steps:
            s["status"], s["attempts"] = "done", 1
        steps[1]["attempts"] = 2
        if independent:
            steps[3]["result"] = {"all_passed": passed, "sha256": "v" * 64, "candidate_sha256": "c" * 64}
            if not passed:
                steps[3]["status"], steps[4]["status"] = "failed", "pending"
        task = {"id": "t-20261206-100000-abcd", "objective": "stockroom", "workflow": "project",
                "mode": "supervised", "status": status, "steps": steps}
        (folder / "task.json").write_text(json.dumps(task), encoding="utf-8")
        ev = [(0, None, "created"), (1, None, "running"), (2, "inspect", "start"), (4, "inspect", "done"),
              (5, "t001", "awaiting-approval"), (65, None, "approved"), (66, None, "running"),
              (70, "t001", "start"), (170, "t001", "failed"), (171, "t001", "correction"),
              (172, "t001", "start"), (272, "t001", "done"), (273, "verify", "start"), (283, "verify", "done"),
              (284, "independent-verify", "start"), (304, "independent-verify", "done" if passed else "failed"),
              (305, "deliver", "start"), (306, "deliver", "done"), (307, None, status)]
        with (folder / "events.jsonl").open("w", encoding="utf-8") as f:
            for sec, step, name in ev:
                detail = {"reason": "acceptance failed"} if name == "failed" else None
                f.write(json.dumps({"utc": t(sec), "task": task["id"], "step": step, "event": name,
                                    "detail": detail}) + "\n")
        log = folder / "steps" / "independent-verify-1"
        log.mkdir(parents=True)
        (log / "independent.log").write_text("PASS a\nFAIL b: x\n28/29 checks passed\n" if not passed
                                             else "29/29 checks passed\n", encoding="utf-8")
        (folder / "deliverables").mkdir()
        (folder / "deliverables" / "changed-files.json").write_text('["stockroom/cli.py"]', encoding="utf-8")

    def test_verified_run(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            self.make_task(folder)
            card = pilot.scorecard(folder)
        self.assertTrue(card["verified_completion"])
        self.assertEqual(card["independent_check"]["score"], {"passed": 29, "total": 29})
        self.assertEqual(card["time_seconds"]["wall"], 307.0)
        self.assertEqual(card["time_seconds"]["waiting_for_approval"], 60.0)
        self.assertEqual(card["time_seconds"]["model_steps"], 200.0)
        self.assertEqual(card["time_seconds"]["by_kind"]["verify"], 30.0)
        self.assertEqual(card["interventions"]["approvals"], 1)
        self.assertEqual(card["interventions"]["total"], 1)
        self.assertEqual(card["failures"]["corrections"], 1)
        self.assertEqual(card["failures"]["failed_attempts"][0]["reason"], "acceptance failed")
        self.assertEqual(card["steps"]["attempts"], 6)
        self.assertEqual(card["changed_files"], ["stockroom/cli.py"])

    def test_hidden_failure_is_not_verified_completion(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            self.make_task(folder, passed=False, status="needs-review")
            card = pilot.scorecard(folder)
        self.assertFalse(card["verified_completion"])
        self.assertEqual(card["independent_check"]["score"], {"passed": 28, "total": 29})

    def test_without_reviewed_verifier_never_counts_as_verified(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            self.make_task(folder, independent=False)
            card = pilot.scorecard(folder)
        self.assertTrue(card["visible_acceptance_passed"])
        self.assertFalse(card["verified_completion"])

    def test_operator_log_and_cli(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "task"
            folder.mkdir()
            self.make_task(folder)
            log = Path(d) / "operator.json"
            log.write_text(json.dumps([{"utc": t(200), "kind": "manual-edit", "note": "fixed import"}]),
                           encoding="utf-8")
            out = Path(d) / "card.json"
            with contextlib.redirect_stdout(io.StringIO()):
                code = cli.main(["pilot-report", str(folder), "--operator-log", str(log), "--out", str(out)])
            card = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual((code, card["interventions"]["manual"], card["interventions"]["total"]), (0, 1, 2))
            log.write_text('{"not": "a list"}', encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(["pilot-report", str(folder), "--operator-log", str(log)]), 1)

    def test_combined_run(self):
        with tempfile.TemporaryDirectory() as d:
            first, second = Path(d) / "a", Path(d) / "b"
            first.mkdir(), second.mkdir()
            self.make_task(first, independent=False)
            self.make_task(second)
            log = Path(d) / "operator.json"
            log.write_text(json.dumps([{"kind": "apply", "note": "applied spec task"}]), encoding="utf-8")
            run = pilot.combined([first, second], operator_log=log)
        totals = run["totals"]
        self.assertTrue(totals["verified_completion"])
        self.assertEqual((totals["tasks"], totals["approvals"], totals["manual_interventions"]), (2, 2, 1))
        self.assertEqual(totals["interventions"], 3)
        self.assertEqual(totals["wall_seconds"], 614.0)
        self.assertEqual(totals["hidden_score"], {"passed": 29, "total": 29})

    def test_unreadable_task(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(pilot.PilotError):
            pilot.scorecard(d)
