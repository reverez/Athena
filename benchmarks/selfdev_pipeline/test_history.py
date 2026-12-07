"""Synthetic end-to-end tests of the pipeline with the #97 scope history.

Real pieces: Git capture, staging, the native tasks.create from the reviewed draft (with the reviewed
verifier), runner.do_inspect writing the coordinator context, #97 receipts, native diff and candidate
digest. Scripted: the agent's edit and the terminal check verdicts. No runner loop, model or inference.
"""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "selfdev_git_export"))
import pipeline  # noqa: E402
from pipeline import PipelineError  # noqa: E402
import test_pipeline  # noqa: E402  (helpers only; its tests run from their own module)
from test_settlement import fixture as settlement_fixture  # noqa: E402
from taskpack import PackError, pack_digest, sha  # noqa: E402
from factory.scope_audit import ScopeError  # noqa: E402
from hermeslab import context, runner, tasks, workflows  # noqa: E402

VERIFIER = b"print('1/1 requirements passed')\n"


def read_tree(root):
    root = Path(root)
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class HistoryTests(unittest.TestCase):
    setUp_base = test_pipeline.PipelineTests.setUp
    prepare = test_pipeline.PipelineTests.prepare
    settlement = test_pipeline.PipelineTests.settlement

    def setUp(self):
        self.setUp_base()
        self.pack["budget"]["attempts"] = 1
        self.pin = pack_digest(self.pack)
        self.private = dict(self.private, manifest_sha256=self.pin, evaluator_sha256=sha(VERIFIER))
        self.state = self.tmp / "state"
        for name in ("tasks", "held", "transitions", "attempts"):
            (self.state / name).mkdir(parents=True)
        self.verifier_file = self.tmp / "verifier.py"
        self.verifier_file.write_bytes(VERIFIER)
        for target, value in ((tasks, "TASKS"), (runner, "TASKS")):
            p = patch.object(target, value, self.state / "tasks")
            p.start()
            self.addCleanup(p.stop)
        for name, value in (("HELD_OUT", self.state / "held"), ("ensure_state", lambda: None)):
            p = patch.object(tasks, name, value)
            p.start()
            self.addCleanup(p.stop)

    # the live slot, scripted
    def create(self, prep):
        d = copy.deepcopy(prep["draft"])  # the reviewer keeps its own draft; create shares step objects
        task = tasks.create(d["objective"], d["workflow"], d["steps"], mode=d["mode"],
                            source=prep["staged"]["source_root"], acceptance=d["acceptance"],
                            criteria=d["criteria"], permissions=d["permissions"],
                            verifier_script=str(self.verifier_file))
        workspace = Path(task["workspace"])
        baseline = self.state / "tasks" / task["id"] / "baseline"
        pipeline.check_copy(prep["record"], prep["record_sha256"], prep["staged"],
                            workspace_root=workspace, baseline_root=baseline)
        return task, workspace, baseline

    def inspect(self, task):
        ok, _ = runner.do_inspect(task, task["steps"][0], lambda *a, **k: None)
        self.assertTrue(ok)
        task["steps"][0].update(status="done", attempts=1)
        task.update(status="awaiting-approval", awaiting_gate="decomposition")

    def open(self, prep, task, workspace, **changes):
        full = read_tree(workspace)
        args = dict(verifier_bytes=VERIFIER, transition_dir=self.state / "transitions",
                    attempt_dir=self.state / "attempts", after_inspect=full,
                    context_bytes=full[pipeline.CONTEXT])
        args.update(changes)
        return pipeline.open_attempt(prep["record"], prep["record_sha256"], task, prep["draft"], self.private, **args)

    def run_task(self, task, workspace, *, out_of_scope=False, verify_writes=False):
        task["approved_gates"] = ["decomposition"]
        task.pop("awaiting_gate", None)
        (workspace / "docs/example.md").write_bytes(b"Revised example\n")
        if out_of_scope:
            (workspace / "utils/helper.py").write_bytes(b"def f(): return 2\n")
        if verify_writes:
            (workspace / "utils/__pycache__").mkdir()
            (workspace / "utils/__pycache__/helper.cpython-312.pyc").write_bytes(b"\0bytecode")
        baseline = self.state / "tasks" / task["id"] / "baseline"
        patch_text, changes = context.diff(baseline, workspace)
        artifacts = {"changes.patch": patch_text.encode("utf-8"),
                     "changed-files.json": json.dumps(changes).encode("utf-8")}
        digest = tasks.candidate_digest(workspace)
        for step in task["steps"]:
            if step["id"] == "inspect":
                continue
            step.update(status="done", attempts=1, result={})
            if step["id"] == "verify":
                step["result"] = {"all_passed": True, "commands": [
                    {"command": [sys.executable, *c["command"][1:]], "returncode": 0, "timed_out": False,
                     "cancelled": False} for c in task["acceptance"]]}
            elif step["id"] == "independent-verify":
                step["result"] = {"all_passed": True, "returncode": 0, "reason": None,
                                  "sha256": sha(VERIFIER), "candidate_sha256": digest}
            elif step["id"] == "deliver":
                step["result"] = {"changed_files": len(changes), "patch_bytes": len(artifacts["changes.patch"])}
        task.update(status="done", runner=None, result={"verified": True, "warnings": []})
        return artifacts, digest

    def full_chain(self, *, out_of_scope=False, verify_writes=False, settlement=False):
        prep = self.prepare()
        task, workspace, baseline = self.create(prep)
        self.inspect(task)
        opened = self.open(prep, task, workspace)
        run, run_pin = opened["run"], opened["run_sha256"]
        artifacts, digest = self.run_task(task, workspace, out_of_scope=out_of_scope, verify_writes=verify_writes)
        final = read_tree(workspace)
        ctx = final[pipeline.CONTEXT]
        finish_pin = pipeline.close_attempt(prep["record"], prep["record_sha256"], run, run_pin, task,
                                            attempt_dir=self.state / "attempts", final=final)
        hist = pipeline.review_history(prep["record"], prep["record_sha256"], run, run_pin, task,
                                       verifier_bytes=VERIFIER, transition_dir=self.state / "transitions",
                                       attempt_dir=self.state / "attempts", finish_sha256=finish_pin,
                                       context_bytes=ctx, final=final)
        raw = json.dumps(task).encode("utf-8")
        args = dict(baseline=read_tree(baseline), before_delivery=final, after_delivery=read_tree(workspace),
                    history_report=hist["report"], history_sha256=hist["report_sha256"], context_bytes=ctx,
                    runtime_candidate_sha256=digest, task_raw=raw, task_pin=sha(raw), task_id=task["id"],
                    python_executable=sys.executable, delivery_artifacts=artifacts,
                    delivery_pins={k: sha(v) for k, v in artifacts.items()})
        if settlement:
            task["session_cleanup"] = settlement_fixture()[0]["session_cleanup"]
            raw = json.dumps(task).encode("utf-8")
            args.update(task_raw=raw, task_pin=sha(raw))
            evidence = self.settlement({"task_pin": sha(raw)})
            observer = json.loads(evidence["observer_raw"])
            observer["task_id"] = task["id"]
            evidence["observer_raw"] = json.dumps(observer).encode("utf-8")
            evidence["observer_pin"] = sha(evidence["observer_raw"])
            args["settlement"] = evidence
        return prep, task, run, run_pin, hist, args

    def settle(self, prep, run, run_pin, args, **changes):
        return pipeline.settle_projected(prep["record"], prep["record_sha256"], run, run_pin, self.pack,
                                         prep["draft"], self.private, **{**args, **changes})

    # positive
    def test_full_chain_with_history_and_projection(self):
        prep, task, run, run_pin, hist, args = self.full_chain()
        self.assertEqual(hist["report"]["inspect_status"], "initial_transition_matched")
        self.assertEqual(hist["report"]["settled_scoped_steps"], ["implement"])
        report = self.settle(prep, run, run_pin, args)
        self.assertEqual(report["status"], "settled_review_required")
        self.assertEqual(report["review"]["changed_paths"], ["docs/example.md"])
        self.assertEqual(report["history_sha256"], hist["report_sha256"])
        self.assertFalse(report["promotion_authorized"])
        self.assertNotIn("#97 pre-delivery history review and full-inventory scope projection", report["unresolved"])

    def test_full_chain_with_settlement_evidence(self):
        prep, task, run, run_pin, hist, args = self.full_chain(settlement=True)
        report = self.settle(prep, run, run_pin, args)
        self.assertTrue(report["settlement_reviewed"])
        self.assertEqual(report["review"]["status"], "combined_evidence_review_required")

    # open_attempt
    def test_open_refuses_wrong_verifier_and_changed_task(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        self.inspect(task)
        with self.assertRaisesRegex(PipelineError, "verifier bytes"):
            self.open(prep, task, workspace, verifier_bytes=b"print('other')\n")
        changed = copy.deepcopy(task)
        changed["steps"][1]["instructions"] = "Also rewrite the helper."
        with self.assertRaisesRegex(PipelineError, "reviewed draft"):
            pipeline.open_attempt(prep["record"], prep["record_sha256"], changed, prep["draft"], self.private,
                                  verifier_bytes=VERIFIER, transition_dir=self.state / "transitions",
                                  attempt_dir=self.state / "attempts", after_inspect=read_tree(workspace),
                                  context_bytes=read_tree(workspace)[pipeline.CONTEXT])
        self.assertEqual(list((self.state / "transitions").iterdir()), [])

    def test_open_refuses_an_approved_gate_and_two_attempts(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        self.inspect(task)
        task["approved_gates"] = ["decomposition"]
        with self.assertRaisesRegex(PipelineError, "unapproved decomposition gate"):
            self.open(prep, task, workspace)
        self.pack["budget"]["attempts"] = 2
        self.pin = pack_digest(self.pack)
        self.private = dict(self.private, manifest_sha256=self.pin)
        prep2 = self.prepare()
        task2, workspace2, _ = self.create(prep2)
        self.inspect(task2)
        with self.assertRaisesRegex(PipelineError, "one attempt"):
            self.open(prep2, task2, workspace2)

    def test_open_refuses_other_workspace_changes_at_the_gate(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        self.inspect(task)
        full = read_tree(workspace)
        with self.assertRaisesRegex(PipelineError, "context bytes"):
            self.open(prep, task, workspace, context_bytes=b"other context\n")
        with self.assertRaisesRegex(ScopeError, "exact new context"):
            self.open(prep, task, workspace, after_inspect={**full, "docs/example.md": b"early edit\n"})
        with self.assertRaisesRegex(ScopeError, "exact new context"):
            self.open(prep, task, workspace, after_inspect={**full, ".hermeslab/extra.py": b"x\n"})

    def test_open_is_write_once(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        self.inspect(task)
        self.open(prep, task, workspace)
        with self.assertRaises(ScopeError):
            self.open(prep, task, workspace)

    # close_attempt / review_history
    def test_out_of_scope_edit_fails_history_review(self):
        with self.assertRaisesRegex(ScopeError, "operator review"):
            self.full_chain(out_of_scope=True)

    def test_verification_writes_fail_history_review(self):
        with self.assertRaisesRegex(ScopeError, "operator review"):
            self.full_chain(verify_writes=True)

    def test_close_refuses_unfinished_task_and_foreign_run(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        self.inspect(task)
        opened = self.open(prep, task, workspace)
        with self.assertRaisesRegex(PipelineError, "finished"):
            pipeline.close_attempt(prep["record"], prep["record_sha256"], opened["run"], opened["run_sha256"],
                                   task, attempt_dir=self.state / "attempts", final=read_tree(workspace))
        edited = dict(opened["run"], agent_step="other")
        with self.assertRaisesRegex(PipelineError, "retained pin"):
            pipeline.close_attempt(prep["record"], prep["record_sha256"], edited, opened["run_sha256"],
                                   task, attempt_dir=self.state / "attempts", final=read_tree(workspace))

    # settle_projected
    def test_settle_refuses_inventory_change_after_history(self):
        prep, task, run, run_pin, hist, args = self.full_chain()
        later = dict(args["after_delivery"], **{"docs/example.md": b"edited after review\n"})
        with self.assertRaisesRegex(PackError, "changed after history review"):
            self.settle(prep, run, run_pin, args, after_delivery=later)

    def test_settle_refuses_extra_files_and_tampered_history(self):
        prep, task, run, run_pin, hist, args = self.full_chain()
        extra = dict(args["before_delivery"], **{"utils/__pycache__/x.pyc": b"\0"})
        with self.assertRaisesRegex(PackError, "unclassified"):
            self.settle(prep, run, run_pin, args, before_delivery=extra, after_delivery=extra)
        forged = dict(hist["report"], attempts=1, task_id="t-other")
        with self.assertRaisesRegex(PackError, "history report pin"):
            self.settle(prep, run, run_pin, args, history_report=forged)
        with self.assertRaisesRegex(PackError, "context"):
            self.settle(prep, run, run_pin, args, context_bytes=b"other context\n")

    def test_settle_refuses_run_record_of_another_task(self):
        prep, task, run, run_pin, hist, args = self.full_chain()
        with self.assertRaisesRegex(PipelineError, "another task"):
            self.settle(prep, run, run_pin, args, task_id="t-20261207-000000-ffff")


if __name__ == "__main__":
    unittest.main()
