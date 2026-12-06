"""Pilot preparation, held-out package integrity and the read-only scorecard (offline, fast).

The slow end-to-end validation (reference passes, every mutant fails, runtime gate) is
benchmarks/factory-pilot/validate.py; it is not run here to keep the portable suite quick.
"""
import ast
import datetime
import hashlib
import contextlib
import io
import json
import shutil
import tempfile
from pathlib import Path

from factory import __main__ as cli
from factory import contract, pilot
from factory.tests import NoNetwork

STOCKROOM = pilot.PILOTS / "stockroom"


def t(seconds):
    return (datetime.datetime(2026, 12, 6, 10, tzinfo=datetime.timezone.utc)
            + datetime.timedelta(seconds=seconds)).isoformat()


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
            # prepare() resolves its destination; on Windows runners the temp folder can be an 8.3 short
            # name (RUNNER~1), so resolve here too before comparing paths.
            dest = Path(d).resolve() / "stockroom-pilot"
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


SPEC = "specs/001-stockroom"
DOCS = {f"{SPEC}/{n}": f"# {n}\n" for n in ("spec.md", "plan.md", "tasks.md")}
VERIFIER = b"import sys\nsys.exit(0)\n"


def write_tree(root, files):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


class RunBuilder:
    """Builds realistic task folders: real workspace, baseline, deliverables and recomputable digests."""

    def __init__(self, root):
        self.root = Path(root)
        self.verifier = self.root / "held-out" / "checks.py"
        self.verifier.parent.mkdir(parents=True)
        self.verifier.write_bytes(VERIFIER)

    def stage_a(self, name="a", start=0, status="done", visible="done", delivered=None, workspace=None):
        folder = self.root / name
        steps = [contract.step("inspect", "I", "inspect"),
                 contract.step("implement", "Write the documents", "agent", ["inspect"], instructions="x"),
                 contract.step("verify", "V", "verify", ["implement"], fixes="implement"),
                 contract.step("deliver", "D", "deliver", ["verify"])]
        for s in steps:
            s["status"], s["attempts"] = "done", 1
        steps[2]["status"] = visible
        self._write(folder, "feature", status, steps, start, 100, workspace if workspace is not None else DOCS)
        delivered = list(DOCS) if delivered is None else delivered
        (folder / "deliverables" / "changed-files.json").write_text(json.dumps(delivered), encoding="utf-8")
        return folder

    def stage_b(self, name="b", start=200, status="done", passed=True, baseline=None, proof=None):
        folder = self.root / name
        workspace = {**DOCS, "stockroom/cli.py": "print('hi')\n"}
        steps = [contract.step("inspect", "I", "inspect"),
                 contract.step("t001", "Build", "agent", ["inspect"], instructions="x"),
                 contract.step("verify", "V", "verify", ["t001"], fixes="t001"),
                 contract.step("independent-verify", "R", "verify", ["verify"], independent_check=True),
                 contract.step("deliver", "D", "deliver", ["independent-verify"])]
        for s in steps:
            s["status"], s["attempts"] = "done", 1
        steps[1]["attempts"] = 2
        if not passed:
            steps[3]["status"], steps[4]["status"] = "failed", "pending"
        task = self._write(folder, "project", status, steps, start, 300, workspace,
                           baseline=DOCS if baseline is None else baseline, independent=passed)
        if proof is not None:
            task["steps"][3]["result"] = proof
            (folder / "task.json").write_text(json.dumps(task), encoding="utf-8")
        log = folder / "steps" / "independent-verify-1"
        log.mkdir(parents=True)
        (log / "independent.log").write_text("29/29 checks passed\n" if passed else "FAIL x: y\n28/29 checks passed\n",
                                             encoding="utf-8")
        (folder / "deliverables" / "changed-files.json").write_text('["stockroom/cli.py"]', encoding="utf-8")
        return folder

    def _write(self, folder, workflow, status, steps, start, length, workspace, baseline=None, independent=False):
        from hermeslab.tasks import candidate_digest

        folder.mkdir()
        write_tree(folder / "workspace", workspace)
        (folder / "baseline").mkdir()
        write_tree(folder / "baseline", baseline or {})
        (folder / "deliverables").mkdir()
        task = {"id": f"t-20261206-10{start // 60:02d}{start % 60:02d}-abcd", "objective": workflow,
                "workflow": workflow, "mode": "supervised", "status": status, "steps": steps,
                "source": "C:/work/pilot/stockroom"}
        if any(s.get("independent_check") for s in steps):
            digest = hashlib.sha256(VERIFIER).hexdigest()
            task["independent_check"] = {"sha256": digest}
            step = next(s for s in steps if s.get("independent_check"))
            step["result"] = {"sha256": digest, "all_passed": independent,
                              "candidate_sha256": candidate_digest(folder / "workspace")}
        (folder / "task.json").write_text(json.dumps(task), encoding="utf-8")
        ev = [(0, None, "created"), (1, None, "running"), (2, "inspect", "start"), (4, "inspect", "done"),
              (5, steps[1]["id"], "awaiting-approval"), (35, None, "approved"), (36, None, "running"),
              (40, steps[1]["id"], "start"), (60, steps[1]["id"], "failed"), (61, steps[1]["id"], "correction"),
              (62, steps[1]["id"], "start"), (82, steps[1]["id"], "done"), (83, "verify", "start"),
              (90, "verify", "done" if steps[2]["status"] == "done" else "failed")]
        if independent or any(s.get("independent_check") for s in steps):
            ev += [(91, "independent-verify", "start"), (95, "independent-verify", "done" if independent else "failed")]
        ev += [(length, None, status)]
        with (folder / "events.jsonl").open("w", encoding="utf-8") as f:
            for sec, step, name in ev:
                detail = {"reason": "acceptance failed"} if name == "failed" else None
                f.write(json.dumps({"utc": t(start + sec), "task": task["id"], "step": step, "event": name,
                                    "detail": detail}) + "\n")
        return task


class Evidence(NoNetwork):
    def setUp(self):
        super().setUp()
        self.runs = RunBuilder(self.enterContext(tempfile.TemporaryDirectory()))

    def card(self, folder, **kw):
        return pilot.scorecard(folder, verifier=kw.pop("verifier", self.runs.verifier), **kw)

    def test_reverified_completion(self):
        card = self.card(self.runs.stage_b())
        self.assertEqual(card["independent_check"]["evidence"], "reverified")
        self.assertTrue(card["verified_completion"])
        self.assertEqual(card["independent_check"]["recorded_score"], {"passed": 29, "total": 29})
        self.assertEqual(card["time_seconds"]["task_wall"], 300.0)
        self.assertEqual(card["time_seconds"]["waiting_for_approval"], 30.0)
        self.assertEqual(card["time_seconds"]["model_steps"], 40.0)
        self.assertEqual((card["interventions"]["approvals"], card["interventions"]["total"]), (1, 1))
        self.assertEqual(card["failures"]["failed_attempts"][0]["reason"], "acceptance failed")

    def test_candidate_changed_after_verification_is_stale(self):
        folder = self.runs.stage_b()
        (folder / "workspace" / "stockroom" / "cli.py").write_text("print('edited')\n", encoding="utf-8")
        card = self.card(folder)
        self.assertEqual(card["independent_check"]["evidence"], "stale")
        self.assertFalse(card["verified_completion"])

    def test_verifier_changed_is_stale(self):
        folder = self.runs.stage_b()
        self.runs.verifier.write_bytes(b"import sys\nsys.exit(1)\n")
        self.assertEqual(self.card(folder)["independent_check"]["evidence"], "stale")

    def test_unreadable_verifier_is_recorded_not_verified(self):
        card = self.card(self.runs.stage_b(), verifier=self.runs.root / "missing" / "checks.py")
        self.assertEqual(card["independent_check"]["evidence"], "recorded")
        self.assertFalse(card["verified_completion"])
        self.assertEqual(card["independent_check"]["recorded_score"], {"passed": 29, "total": 29})

    def test_malformed_proofs(self):
        digest = hashlib.sha256(VERIFIER).hexdigest()
        cases = {
            "string-true": {"sha256": digest, "all_passed": "true", "candidate_sha256": "c" * 64},
            "no-candidate": {"sha256": digest, "all_passed": True},
            "other-verifier": {"sha256": "f" * 64, "all_passed": True, "candidate_sha256": "c" * 64},
            "not-a-dict": ["all_passed", True],
        }
        for i, (name, proof) in enumerate(cases.items()):
            with self.subTest(name):
                card = self.card(self.runs.stage_b(name=f"b{i}", proof=proof))
                self.assertEqual(card["independent_check"]["evidence"], "malformed")
                self.assertFalse(card["verified_completion"])

    def test_failed_and_absent_verifier(self):
        failed = self.card(self.runs.stage_b(passed=False, status="needs-review"))
        self.assertEqual(failed["independent_check"]["evidence"], "failed")
        self.assertEqual(failed["independent_check"]["recorded_score"], {"passed": 28, "total": 29})
        absent = self.card(self.runs.stage_a())
        self.assertEqual(absent["independent_check"]["evidence"], "absent")
        self.assertTrue(absent["visible_acceptance_passed"])
        self.assertFalse(absent["verified_completion"])

    def test_missing_or_broken_event_log_makes_timing_unavailable(self):
        def log(*events):
            return "".join(json.dumps({"utc": utc, "event": name}) + "\n" for utc, name in events)

        cases = {"missing": None, "empty": "", "one-event": log((t(0), "created")),
                 "bad-utc": log(("soon", "created"), ("later", "done")),
                 "out-of-order": log((t(9), "created"), (t(0), "done"))}
        for i, (name, text) in enumerate(cases.items()):
            with self.subTest(name):
                folder = self.runs.stage_b(name=f"e{i}")
                if text is None:
                    (folder / "events.jsonl").unlink()
                else:
                    (folder / "events.jsonl").write_text(text, encoding="utf-8")
                times = self.card(folder)["time_seconds"]
                self.assertEqual(times["timing"], "unavailable")
                for key in ("task_wall", "waiting_for_approval", "model_steps", "by_kind"):
                    self.assertEqual(times[key], "unavailable", key)

    def test_unreadable_task(self):
        with self.assertRaises(pilot.PilotError):
            pilot.scorecard(self.runs.root)


class PilotRun(NoNetwork):
    def setUp(self):
        super().setUp()
        self.runs = RunBuilder(self.enterContext(tempfile.TemporaryDirectory()))

    def run_card(self, a, b, **kw):
        return pilot.combined(a, b, verifier=self.runs.verifier, spec_folder=SPEC, **kw)

    def test_success_needs_both_stages_and_lineage(self):
        run = self.run_card(self.runs.stage_a(), self.runs.stage_b())
        self.assertTrue(run["pilot_success"], run["reasons"])
        self.assertTrue(run["lineage"]["ok"])
        totals = run["totals"]
        self.assertEqual(totals["end_to_end_wall_seconds"], 500.0)  # A starts at 0 s, B ends at 200 + 300 s
        self.assertEqual(totals["summed_task_wall_seconds"], 400.0)
        self.assertEqual(totals["between_tasks_seconds"], 100.0)
        self.assertEqual(totals["independent_evidence"], "reverified")
        self.assertEqual(totals["approvals"], 2)

    def test_missing_stage_a(self):
        run = self.run_card(None, self.runs.stage_b())
        self.assertFalse(run["pilot_success"])
        self.assertIn("stage A (specification) missing", run["reasons"])

    def test_failed_stage_a(self):
        for i, kw in enumerate(({"status": "needs-review"}, {"visible": "failed"})):
            with self.subTest(kw=kw):
                run = self.run_card(self.runs.stage_a(name=f"a{i}", **kw), self.runs.stage_b(name=f"b{i}"))
                self.assertFalse(run["pilot_success"])
                self.assertTrue(any("stage A did not complete" in r for r in run["reasons"]))

    def test_unrelated_stage_a_breaks_lineage(self):
        other = {k: v + "changed later\n" for k, v in DOCS.items()}
        run = self.run_card(self.runs.stage_a(), self.runs.stage_b(baseline=other))
        self.assertFalse(run["pilot_success"])
        self.assertTrue(all("different content" in p for p in run["lineage"]["problems"]))

    def test_stage_a_without_spec_documents(self):
        run = self.run_card(self.runs.stage_a(delivered=["README.md"], workspace={"README.md": "x\n"}),
                            self.runs.stage_b())
        self.assertFalse(run["pilot_success"])
        self.assertTrue(any("did not deliver" in p for p in run["lineage"]["problems"]))

    def test_stage_b_before_stage_a_finished(self):
        run = self.run_card(self.runs.stage_a(), self.runs.stage_b(start=50))
        self.assertFalse(run["pilot_success"])
        self.assertIn("stage B was created before stage A finished", run["lineage"]["problems"])

    def test_missing_event_log_fails_lineage_and_timing(self):
        for label in ("a", "b"):
            with self.subTest(stage=label):
                a, b = self.runs.stage_a(name=f"a-{label}"), self.runs.stage_b(name=f"b-{label}")
                ({"a": a, "b": b}[label] / "events.jsonl").unlink()
                run = self.run_card(a, b)
                self.assertFalse(run["pilot_success"])
                self.assertIn(f"stage {label.upper()} has no valid start and end events", run["lineage"]["problems"])
                for key in ("end_to_end_wall_seconds", "summed_task_wall_seconds", "between_tasks_seconds",
                            "waiting_for_approval_seconds", "model_step_seconds"):
                    self.assertEqual(run["totals"][key], "unavailable", key)

    def test_identical_stages_are_rejected(self):
        b = self.runs.stage_b()
        run = self.run_card(b, b)  # same folder, same task ID twice
        self.assertFalse(run["pilot_success"])
        self.assertIn("stage A and stage B are the same task", run["lineage"]["problems"])
        copy = self.runs.root / "b-copy"
        shutil.copytree(b, copy)  # same task ID in a different folder
        run = self.run_card(copy, b)
        self.assertFalse(run["pilot_success"])
        self.assertIn("stage A and stage B are the same task", run["lineage"]["problems"])

    def test_spec_folder_is_mandatory_and_safe(self):
        a, b = self.runs.stage_a(), self.runs.stage_b()
        default = pilot.combined(a, b, verifier=self.runs.verifier)  # direct caller, no spec_folder
        self.assertEqual(SPEC, pilot.DEFAULT_SPEC_FOLDER)
        self.assertTrue(default["pilot_success"], default["reasons"])
        self.assertEqual(sorted(default["lineage"]["files"]), sorted(DOCS))
        for bad in (None, "", "/", "..", "specs/../..", "C:/specs", "/abs/specs"):
            with self.subTest(bad=bad), self.assertRaises(pilot.PilotError):
                pilot.combined(a, b, verifier=self.runs.verifier, spec_folder=bad)

    def test_stale_stage_b_fails_the_run(self):
        b = self.runs.stage_b()
        (b / "workspace" / "stockroom" / "cli.py").write_text("print('edited')\n", encoding="utf-8")
        run = self.run_card(self.runs.stage_a(), b)
        self.assertFalse(run["pilot_success"])
        self.assertEqual(run["totals"]["independent_evidence"], "stale")

    def test_cli_and_operator_log(self):
        a, b = self.runs.stage_a(), self.runs.stage_b()
        log = self.runs.root / "operator.json"
        log.write_text(json.dumps([{"kind": "apply", "note": "applied stage A"}]), encoding="utf-8")
        out = self.runs.root / "card.json"
        argv = ["pilot-report", "--stage-a", str(a), "--stage-b", str(b), "--operator-log", str(log),
                "--verifier", str(self.runs.verifier), "--out", str(out)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(argv), 0)
        run = json.loads(out.read_text(encoding="utf-8"))
        self.assertTrue(run["pilot_success"])
        self.assertEqual((run["totals"]["manual_interventions"], run["totals"]["interventions"]), (1, 3))
        log.write_text('{"not": "a list"}', encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(argv), 1)
            self.assertEqual(cli.main(["pilot-report"]), 2)
