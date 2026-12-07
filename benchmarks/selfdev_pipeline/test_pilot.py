"""End-to-end offline test of the attended-pilot wiring against the native task store on disk.

Real: Git capture and staging, native tasks.create from the reviewed draft (task.json published on disk,
verifier held out), runner.do_inspect, runner.do_deliver writing the real deliverables, tasks.save,
bounded capture, custody files. Scripted: the agent's edit and the verify/independent-verify verdicts
(the native verifier pin and candidate digest are real). No runner loop, model, inference or cleanup.
"""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pilot  # noqa: E402
from pilot import PipelineError  # noqa: E402
import test_history  # noqa: E402  (helpers only)
from taskpack import pack_digest, sha  # noqa: E402
from factory.scope_audit import ScopeError  # noqa: E402
from hermeslab import runner, tasks  # noqa: E402

VERIFIER = test_history.VERIFIER


class PilotTests(unittest.TestCase):
    setUp_base = test_history.HistoryTests.setUp_base
    setUp_history = test_history.HistoryTests.setUp
    settlement = test_history.HistoryTests.settlement

    def setUp(self):
        self.setUp_history()
        self.custody = pilot.Custody(self.tmp / "custody")

    def start(self):
        return pilot.start(self.custody, self.pack, expected_pack_sha256=self.pin, policy=self.policy,
                           check_registry=self.registry, expected_registry_sha256=pack_digest(self.registry),
                           private_reference=self.private, repo=self.git.repo, git=self.git.git,
                           scratch_parent=self.scratch)

    def step(self, name, **kw):
        return getattr(pilot, name)(self.custody, verifier_path=self.verifier_file, **kw)

    # the operator's runtime actions, scripted with native functions
    def load(self, task_id):
        return json.loads((tasks.TASKS / task_id / "task.json").read_text(encoding="utf-8"))

    def run_to_gate(self, task_id):
        task = self.load(task_id)
        ok, _ = runner.do_inspect(task, task["steps"][0], lambda *a, **k: None)
        self.assertTrue(ok)
        task["steps"][0].update(status="done", attempts=1)
        task.update(status="awaiting-approval", awaiting_gate="decomposition")
        tasks.save(task)

    def run_to_end(self, task_id, *, edit=b"Revised example\n"):
        task = self.load(task_id)
        task.setdefault("approved_gates", []).append(task.pop("awaiting_gate"))
        workspace = Path(task["workspace"])
        (workspace / "docs/example.md").write_bytes(edit)
        digest = tasks.candidate_digest(workspace)
        for step in task["steps"][1:]:
            step.update(status="done", attempts=1, result={})
            if step["id"] == "verify":
                step["result"] = {"all_passed": True, "commands": [
                    {"command": [sys.executable, *c["command"][1:]], "returncode": 0, "timed_out": False,
                     "cancelled": False} for c in task["acceptance"]]}
            elif step["id"] == "independent-verify":
                step["result"] = {"all_passed": True, "returncode": 0, "reason": None,
                                  "sha256": sha(VERIFIER), "candidate_sha256": digest}
            elif step["id"] == "deliver":
                ok, out = runner.do_deliver(task, step, lambda *a, **k: None)
                self.assertTrue(ok, out)
                step["result"] = out
        task.update(status="done", runner=None, result={"verified": True, "warnings": []})
        tasks.save(task)
        return task

    def through_review(self):
        self.start()
        created = self.step("create")
        task_id = created["task_id"]
        self.run_to_gate(task_id)
        self.step("gate")
        self.run_to_end(task_id)
        self.step("review")
        return task_id

    # positive
    def test_attended_chain_on_the_native_task_store(self):
        task_id = self.through_review()
        report = self.step("settle", python_executable=sys.executable)
        self.assertEqual(report["status"], "settled_with_history_review_required")
        self.assertEqual(report["review"]["changed_paths"], ["docs/example.md"])
        self.assertFalse(report["promotion_authorized"])
        self.assertFalse(report["execution_authorized"])
        self.assertEqual(self.custody.get("create")["task_id"], task_id)
        self.assertEqual(sorted(p.name for p in self.custody.root.glob("*.json")),
                         ["create.json", "gate.json", "review.json", "settle.json", "start.json"])

    def test_cli_runs_the_start_step(self):
        files = {}
        for name, value in (("pack", self.pack), ("policy", self.policy), ("registry", self.registry),
                            ("private", self.private)):
            files[name] = self.tmp / f"{name}.json"
            files[name].write_text(json.dumps(value), encoding="utf-8")
        argv = ["start", "--custody", str(self.tmp / "cli-custody"), "--pack", str(files["pack"]),
                "--pack-sha256", self.pin, "--policy", str(files["policy"]), "--registry", str(files["registry"]),
                "--registry-sha256", pack_digest(self.registry), "--private-reference", str(files["private"]),
                "--repo", str(self.git.repo), "--git", self.git.git, "--scratch", str(self.scratch)]
        self.assertEqual(pilot.main(argv), 0)
        self.assertEqual(pilot.main(argv), 2)  # write-once: a second start is refused

    # negative
    def test_custody_must_be_outside_the_task_store_and_stage(self):
        inside = pilot.Custody(tasks.TASKS / "custody")
        with self.assertRaisesRegex(PipelineError, "custody overlaps"):
            pilot.start(inside, self.pack, expected_pack_sha256=self.pin, policy=self.policy,
                        check_registry=self.registry, expected_registry_sha256=pack_digest(self.registry),
                        private_reference=self.private, repo=self.git.repo, git=self.git.git,
                        scratch_parent=self.scratch)

    def test_steps_are_write_once_and_ordered(self):
        self.start()
        with self.assertRaisesRegex(PipelineError, "already retained"):
            self.start()
        with self.assertRaises(FileNotFoundError):
            self.step("gate")

    def test_gate_refuses_a_hard_link_in_the_workspace(self):
        self.start()
        task_id = self.step("create")["task_id"]
        self.run_to_gate(task_id)
        workspace = tasks.TASKS / task_id / "workspace"
        os.link(workspace / "utils/helper.py", self.tmp / "outside-link.py")
        with self.assertRaisesRegex(ScopeError, "hard link"):
            self.step("gate")
        self.assertFalse((self.custody.root / "gate.json").exists())

    def test_gate_refuses_a_task_changed_after_create(self):
        self.start()
        task_id = self.step("create")["task_id"]
        self.run_to_gate(task_id)
        task = self.load(task_id)
        task["steps"][1]["instructions"] = "Also rewrite the helper."
        tasks.save(task)
        with self.assertRaisesRegex(PipelineError, "frozen plan"):
            self.step("gate")

    def test_review_refuses_an_out_of_scope_edit(self):
        self.start()
        task_id = self.step("create")["task_id"]
        self.run_to_gate(task_id)
        self.step("gate")
        (tasks.TASKS / task_id / "workspace" / "utils/helper.py").write_bytes(b"def f(): return 2\n")
        self.run_to_end(task_id)
        with self.assertRaisesRegex(ScopeError, "operator review"):
            self.step("review")
        self.assertFalse((self.custody.root / "review.json").exists())

    def test_settle_refuses_a_task_republished_after_review(self):
        task_id = self.through_review()
        task = self.load(task_id)
        task["result"]["note"] = "republished"  # save() restamps "updated" at one-second resolution
        tasks.save(task)
        with self.assertRaisesRegex(PipelineError, "changed after the history review"):
            self.step("settle", python_executable=sys.executable)

    def test_settle_refuses_workspace_drift_after_review(self):
        task_id = self.through_review()
        (tasks.TASKS / task_id / "workspace" / "docs/example.md").write_bytes(b"edited after review\n")
        with self.assertRaises((PipelineError, ScopeError, ValueError)):
            self.step("settle", python_executable=sys.executable)

    def test_settle_refuses_edited_deliverables(self):
        task_id = self.through_review()
        patch_file = tasks.TASKS / task_id / "deliverables" / "changes.patch"
        patch_file.write_bytes(patch_file.read_bytes() + b"\n+injected\n")
        with self.assertRaises((PipelineError, ValueError)):
            self.step("settle", python_executable=sys.executable)

    def test_retained_context_is_checked_against_its_pin(self):
        task_id = self.through_review()
        ctx = self.custody.root / "context.bin"
        ctx.write_bytes(ctx.read_bytes() + b" ")
        with self.assertRaisesRegex(PipelineError, "retained bytes differ"):
            self.step("settle", python_executable=sys.executable)
        self.assertTrue(task_id)

    # capture and custody primitives (races simulated by patching the capture or the read)
    def test_observe_refuses_a_workspace_that_changes_between_passes(self):
        root = self.tmp / "ws"
        (root / "a").mkdir(parents=True)
        (root / "a" / "x.txt").write_bytes(b"x")
        real = pilot.inventory.capture
        calls = []

        def drifting(path, **kw):
            calls.append(1)
            if len(calls) == 2:
                (root / "a" / "x.txt").write_bytes(b"changed")
            return real(path, **kw)
        with patch.object(pilot.inventory, "capture", drifting):
            with self.assertRaisesRegex(PipelineError, "changed during observation"):
                pilot.observe(root)
        with patch.object(pilot, "read_plain", lambda path, limit: b"other bytes"):
            with self.assertRaisesRegex(PipelineError, "between inventory and read"):
                pilot.observe(root)
        self.assertEqual(pilot.observe(root), {"a/x.txt": b"changed"})

    def test_read_plain_refuses_hard_links(self):
        target = self.tmp / "plain.txt"
        target.write_bytes(b"x")
        self.assertEqual(pilot.read_plain(target), b"x")
        os.link(target, self.tmp / "second-name.txt")
        with self.assertRaisesRegex(PipelineError, "single-link"):
            pilot.read_plain(target)

    def test_custody_refuses_an_edited_entry(self):
        self.start()
        path = self.custody.root / "start.json"
        entry = json.loads(path.read_bytes())
        entry["value"]["record_sha256"] = "0" * 64
        path.write_text(json.dumps(entry), encoding="utf-8")
        with self.assertRaisesRegex(PipelineError, "inconsistent"):
            self.custody.get("start")

    def test_published_task_must_carry_its_own_id(self):
        self.start()
        task_id = self.step("create")["task_id"]
        task = self.load(task_id)
        task["id"] = "t-20261207-000000-ffff"
        (tasks.TASKS / task_id / "task.json").write_text(json.dumps(task), encoding="utf-8")
        with self.assertRaisesRegex(PipelineError, "another task"):
            self.step("gate")


if __name__ == "__main__":
    unittest.main()
