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
from export import ExportError  # noqa: E402
from factory.scope_audit import ScopeError  # noqa: E402
from hermeslab import context, runner, tasks, workflows  # noqa: E402

VERIFIER = b"print('1/1 requirements passed')\n"


def read_tree(root):
    """The bounded capture the pilot uses: no links, reparse points, hard links or case aliases."""
    from pilot import observe
    return observe(root)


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
    def create(self, prep, freeze=True):
        d = copy.deepcopy(prep["draft"])  # the reviewer keeps its own draft; create shares step objects
        task = tasks.create(d["objective"], d["workflow"], d["steps"], mode=d["mode"],
                            source=prep["staged"]["source_root"], acceptance=d["acceptance"],
                            criteria=d["criteria"], permissions=d["permissions"],
                            verifier_script=str(self.verifier_file))
        workspace = Path(task["workspace"])
        baseline = self.state / "tasks" / task["id"] / "baseline"
        if freeze:
            self.frozen = self.freeze(prep, task)
        return task, workspace, baseline

    def freeze(self, prep, task, **changes):
        args = dict(verifier_bytes=VERIFIER)
        args.update(changes)
        return pipeline.freeze_task(prep["record"], prep["record_sha256"], prep["staged"], task, prep["draft"],
                                    self.private, **args)

    def inspect(self, task):
        ok, _ = runner.do_inspect(task, task["steps"][0], lambda *a, **k: None)
        self.assertTrue(ok)
        task["steps"][0].update(status="done", attempts=1)
        task.update(status="awaiting-approval", awaiting_gate="decomposition")

    def open(self, prep, task, workspace, frozen=None, **changes):
        frozen = frozen or self.frozen
        full = read_tree(workspace)
        args = dict(verifier_bytes=VERIFIER, transition_dir=self.state / "transitions",
                    attempt_dir=self.state / "attempts", after_inspect=full,
                    context_bytes=full[pipeline.CONTEXT])
        args.update(changes)
        return pipeline.open_attempt(prep["record"], prep["record_sha256"], frozen["prepared"],
                                     frozen["prepared_sha256"], task, **args)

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
        if settlement:
            task["session_cleanup"] = settlement_fixture()[0]["session_cleanup"]
            task["updated"] = self.at(task, 150)
        raw = json.dumps(task).encode("utf-8")  # the final receipt, pinned once by the reviewer
        final = read_tree(workspace)
        ctx = final[pipeline.CONTEXT]
        finish_pin = pipeline.close_attempt(prep["record"], prep["record_sha256"], run, run_pin, task_raw=raw,
                                            task_pin=sha(raw), verifier_bytes=VERIFIER,
                                            attempt_dir=self.state / "attempts", final=final)
        self.finish_pin, self.final = finish_pin, final
        hist = pipeline.review_history(prep["record"], prep["record_sha256"], run, run_pin, task_raw=raw,
                                       task_pin=sha(raw), verifier_bytes=VERIFIER,
                                       transition_dir=self.state / "transitions",
                                       attempt_dir=self.state / "attempts", finish_sha256=finish_pin,
                                       context_bytes=ctx, final=final)
        args = dict(baseline=read_tree(baseline), before_delivery=final, after_delivery=read_tree(workspace),
                    history_report=hist["report"], history_sha256=hist["history_sha256"], verifier_bytes=VERIFIER,
                    context_bytes=ctx, runtime_candidate_sha256=digest, task_raw=raw, task_pin=sha(raw),
                    task_id=task["id"], python_executable=sys.executable, delivery_artifacts=artifacts,
                    delivery_pins={k: sha(v) for k, v in artifacts.items()})
        if settlement:
            evidence = self.settlement({"task_pin": sha(raw)})
            session = json.loads(evidence["session_raw"])
            session.update(started=self.at(task, 60), ready_at=self.at(task, 61), ended=self.at(task, 120))
            evidence["session_raw"] = json.dumps(session).encode("utf-8")
            evidence["session_pin"] = sha(evidence["session_raw"])
            observer = json.loads(evidence["observer_raw"])
            observer.update(slot_started=self.at(task, -30), slot_ended=self.at(task, 160),
                            observed_at=self.at(task, 170), session_sha256=evidence["session_pin"])
            observer["task_id"] = task["id"]
            evidence["observer_raw"] = json.dumps(observer).encode("utf-8")
            evidence["observer_pin"] = sha(evidence["observer_raw"])
            args["settlement"] = evidence
        return prep, task, run, run_pin, hist, args

    @staticmethod
    def at(task, seconds):
        import datetime
        return (datetime.datetime.fromisoformat(task["created"])
                + datetime.timedelta(seconds=seconds)).isoformat(timespec="seconds")

    def settle(self, prep, run, run_pin, args, **changes):
        return pipeline.settle_projected(prep["record"], prep["record_sha256"], run, run_pin, self.pack,
                                         prep["draft"], self.private, **{**args, **changes})

    # positive
    def test_full_chain_with_history_and_projection(self):
        prep, task, run, run_pin, hist, args = self.full_chain()
        self.assertEqual(hist["report"]["inspect_status"], "initial_transition_matched")
        self.assertEqual(hist["report"]["settled_scoped_steps"], ["implement"])
        report = self.settle(prep, run, run_pin, args)
        self.assertEqual(report["status"], "settled_with_history_review_required")
        self.assertEqual(report["review"]["changed_paths"], ["docs/example.md"])
        self.assertEqual(report["history_sha256"], hist["history_sha256"])
        self.assertFalse(report["promotion_authorized"])
        self.assertNotIn("#97 pre-delivery history review and full-inventory scope projection", report["unresolved"])

    def test_full_chain_with_settlement_evidence(self):
        prep, task, run, run_pin, hist, args = self.full_chain(settlement=True)
        report = self.settle(prep, run, run_pin, args)
        self.assertTrue(report["settlement_reviewed"])
        self.assertEqual(report["review"]["status"], "combined_evidence_review_required")

    # open_attempt
    # freeze_task
    def test_freeze_refuses_wrong_verifier_changed_task_and_two_attempts(self):
        prep = self.prepare()
        task, _, _ = self.create(prep, freeze=False)
        with self.assertRaisesRegex(PipelineError, "verifier bytes"):
            self.freeze(prep, task, verifier_bytes=b"print('other')\n")
        changed = copy.deepcopy(task)
        changed["steps"][1]["instructions"] = "Also rewrite the helper."
        with self.assertRaisesRegex(PipelineError, "reviewed draft"):
            self.freeze(prep, changed)
        self.pack["budget"]["attempts"] = 2
        self.pin = pack_digest(self.pack)
        self.private = dict(self.private, manifest_sha256=self.pin)
        prep2 = self.prepare()
        task2, _, _ = self.create(prep2, freeze=False)
        with self.assertRaisesRegex(PipelineError, "one attempt"):
            self.freeze(prep2, task2)

    def test_freeze_refuses_source_and_workspace_substitution(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep, freeze=False)
        other = self.tmp / "other-stage"
        other.mkdir()
        with self.assertRaisesRegex(PipelineError, "record's stage"):
            self.freeze(prep, dict(task, source=str(other)))
        # another root with the same task id and identical workspace and baseline bytes: the copy review
        # would pass there, so only the anchor to the native task root refuses it
        for name, root in (("other name", self.tmp / "elsewhere" / "workspace"),
                           ("same id", self.tmp / "elsewhere" / task["id"] / "workspace")):
            with self.subTest(name):
                for kind in ("workspace", "baseline"):
                    src = workspace.parent / kind
                    for rel, data in read_tree(src).items():
                        target = root.parent / kind / rel
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(data)
                with self.assertRaisesRegex(PipelineError, "native task directory"):
                    self.freeze(prep, dict(task, workspace=str(root)))
        frozen = self.freeze(prep, task)
        self.assertEqual(Path(frozen["prepared"]["workspace_root"]), workspace.resolve())

    def test_freeze_runs_the_copy_review_itself(self):
        # the copy review cannot be skipped: a workspace drifting from the record fails freeze
        prep = self.prepare()
        task, workspace, _ = self.create(prep, freeze=False)
        (workspace / "docs/example.md").write_bytes(b"edited before freeze\n")
        with self.assertRaises(ExportError):
            self.freeze(prep, task)

    def test_freeze_refuses_a_task_that_already_started(self):
        prep = self.prepare()
        task, _, _ = self.create(prep, freeze=False)
        # state only, workspace untouched, so the copy review passes and the pristine check decides
        for name, change in (("gate", lambda t: t.update(status="awaiting-approval", awaiting_gate="decomposition")),
                             ("runner", lambda t: t.update(runner={"pid": 1})),
                             ("attempt", lambda t: t["steps"][0].update(status="done", attempts=1))):
            with self.subTest(name):
                changed = copy.deepcopy(task)
                change(changed)
                with self.assertRaisesRegex(ScopeError, "already active|not pristine"):
                    self.freeze(prep, changed)

    # open_attempt
    def test_open_refuses_plan_drift_after_freeze(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        self.inspect(task)
        drifts = {"workspace": lambda t: t.update(workspace=str(self.tmp / "x" / t["id"] / "workspace")),
                  "source": lambda t: t.update(source=str(self.tmp)),
                  "source_copy": lambda t: t.update(source_copy={"files": 0}),
                  "instructions": lambda t: t["steps"][1].update(instructions="Also rewrite the helper.")}
        for name, change in drifts.items():
            with self.subTest(name):
                changed = copy.deepcopy(task)
                change(changed)
                with self.assertRaisesRegex(PipelineError, "frozen plan"):
                    self.open(prep, changed, workspace)
        with self.assertRaisesRegex(ScopeError, "verifier"):
            self.open(prep, task, workspace, verifier_bytes=b"print('other')\n")
        self.assertEqual(list((self.state / "transitions").iterdir()), [])

    def test_open_refuses_another_prepared_task_or_edited_record(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        first = self.frozen
        task2, _, _ = self.create(prep)  # same draft and stage, another task
        self.inspect(task)
        with self.assertRaisesRegex(PipelineError, "another task"):
            self.open(prep, task, workspace, frozen=self.frozen)
        edited = {"prepared": dict(first["prepared"], plan_sha256="0" * 64),
                  "prepared_sha256": first["prepared_sha256"]}
        with self.assertRaisesRegex(PipelineError, "retained pin"):
            self.open(prep, task, workspace, frozen=edited)
        self.assertNotEqual(task2["id"], task["id"])

    def test_open_refuses_an_approved_gate_or_a_runner(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        self.inspect(task)
        for name, change in (("approved", lambda t: t.update(approved_gates=["decomposition"])),
                             ("runner", lambda t: t.update(runner={"pid": 1})),
                             ("no gate", lambda t: t.pop("awaiting_gate"))):
            with self.subTest(name):
                changed = copy.deepcopy(task)
                change(changed)
                with self.assertRaisesRegex(PipelineError, "unapproved decomposition gate"):
                    self.open(prep, changed, workspace)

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
        def close(run=opened["run"], run_pin=opened["run_sha256"], receipt=task, attempt_dir=None):
            raw = json.dumps(receipt).encode("utf-8")
            return pipeline.close_attempt(prep["record"], prep["record_sha256"], run, run_pin, task_raw=raw,
                                          task_pin=sha(raw), verifier_bytes=VERIFIER,
                                          attempt_dir=attempt_dir or self.state / "attempts",
                                          final=read_tree(workspace))
        with self.assertRaisesRegex(PipelineError, "finished"):
            close()
        with self.assertRaisesRegex(PipelineError, "retained pin"):
            close(run=dict(opened["run"], agent_step="other"))
        done = copy.deepcopy(task)
        for step in done["steps"]:
            step.update(status="done", attempts=1)
        done.update(status="done", runner=None)
        with self.assertRaisesRegex(PipelineError, "one agent attempt"):
            close(receipt=dict(done, steps=[dict(s, attempts=True) for s in done["steps"]]))
        with self.assertRaisesRegex(PipelineError, "another task"):
            close(receipt=dict(done, id="t-20261207-000000-ffff"))
        with self.assertRaisesRegex(PipelineError, "frozen plan"):
            close(receipt=dict(done, source=str(self.tmp)))
        with self.assertRaisesRegex(PipelineError, "attempt_dir differs"):
            close(receipt=done, attempt_dir=self.state / "transitions")
        self.assertEqual(list((self.state / "attempts").glob("*.finish.json")), [])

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
        with self.assertRaisesRegex(PipelineError, "differs from the reviewed history"):
            self.settle(prep, run, run_pin, args, history_report=forged)
        with self.assertRaisesRegex(PackError, "context"):
            self.settle(prep, run, run_pin, args, context_bytes=b"other context\n")

    def test_settle_refuses_another_final_receipt_with_the_same_files(self):
        # changed terminal metadata the receipt review does not compare; candidate inventory unchanged
        prep, task, run, run_pin, hist, args = self.full_chain()
        for name, change in (("workspace", lambda t: t.update(workspace=str(self.tmp / "other"))),
                             ("source", lambda t: t.update(source=str(self.tmp))),
                             ("updated", lambda t: t.update(updated="2026-12-07T00:00:00Z"))):
            with self.subTest(name):
                changed = copy.deepcopy(task)
                change(changed)
                raw = json.dumps(changed).encode("utf-8")
                with self.assertRaisesRegex(PipelineError, "differs from the reviewed history"):
                    self.settle(prep, run, run_pin, args, task_raw=raw, task_pin=sha(raw))
        with self.assertRaisesRegex(PipelineError, "differ from their pin"):
            self.settle(prep, run, run_pin, args, task_pin="0" * 64)

    def test_settle_checks_the_receipt_itself_even_with_an_untrustworthy_history_pin(self):
        # defence in depth: a history pin computed for unreviewed bytes (custody failure) still cannot
        # carry a receipt with another static plan or another task identity into settlement
        prep, task, run, run_pin, hist, args = self.full_chain()
        for name, change, message in (
                ("workspace", lambda t: t.update(workspace=str(self.tmp / "other")), "frozen plan"),
                ("id", lambda t: t.update(id="t-20261207-000000-ffff"), "another task")):
            with self.subTest(name):
                changed = copy.deepcopy(task)
                change(changed)
                raw = json.dumps(changed).encode("utf-8")
                forged = pack_digest(pipeline._history_binding(run_pin, sha(raw), hist["report"]))
                with self.assertRaisesRegex(PipelineError, message):
                    self.settle(prep, run, run_pin, args, task_raw=raw, task_pin=sha(raw), history_sha256=forged)

    def test_history_review_refuses_unpinned_receipt_bytes(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        self.inspect(task)
        opened = self.open(prep, task, workspace)
        raw = json.dumps(task).encode("utf-8")
        with self.assertRaisesRegex(PipelineError, "differ from their pin"):
            pipeline.review_history(prep["record"], prep["record_sha256"], opened["run"], opened["run_sha256"],
                                    task_raw=raw, task_pin=sha(raw + b" "), verifier_bytes=VERIFIER,
                                    transition_dir=self.state / "transitions", attempt_dir=self.state / "attempts",
                                    finish_sha256="0" * 64, context_bytes=b"x", final={"a": b"b"})

    def test_settle_refuses_run_record_of_another_task(self):
        prep, task, run, run_pin, hist, args = self.full_chain()
        with self.assertRaisesRegex(PipelineError, "another task"):
            self.settle(prep, run, run_pin, args, task_id="t-20261207-000000-ffff")

    # adversarial review findings (fresh-context review of 78d8056)
    def test_freeze_refuses_aliases_of_the_native_workspace(self):
        import _winapi
        prep = self.prepare()
        task, workspace, _ = self.create(prep, freeze=False)
        task_dir = workspace.parent
        alias = self.tmp / "alias" / task["id"]
        alias.parent.mkdir()
        _winapi.CreateJunction(str(task_dir), str(alias))
        self.addCleanup(lambda: alias.exists() and alias.rmdir())
        for name, path in (("junction", str(alias / "workspace")),
                           ("unresolved", str(task_dir) + "\.\workspace"),
                           ("case", str(workspace).swapcase())):
            with self.subTest(name), self.assertRaisesRegex(PipelineError, "native task directory"):
                self.freeze(prep, dict(task, workspace=path))
        with self.assertRaisesRegex(PipelineError, "record's stage"):
            self.freeze(prep, dict(task, source=task["source"] + "\\."))
        with self.assertRaisesRegex(PipelineError, "private reference"):
            pipeline.freeze_task(
                prep["record"], prep["record_sha256"], prep["staged"], task, prep["draft"],
                dict(self.private, reviewer_id="other"), verifier_bytes=VERIFIER)

    def test_receipt_directories_are_distinct_outside_the_task_and_recorded(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        self.inspect(task)
        with self.assertRaisesRegex(PipelineError, "receipt directories"):
            self.open(prep, task, workspace, attempt_dir=self.state / "transitions")
        inside = workspace.parent / "receipts"
        inside.mkdir()
        with self.assertRaisesRegex(PipelineError, "receipt directories"):
            self.open(prep, task, workspace, attempt_dir=inside)
        opened = self.open(prep, task, workspace)
        self.assertEqual(opened["run"]["attempt_dir"], str((self.state / "attempts").resolve()))

    def test_run_and_prepared_records_are_bound_to_their_custody_record(self):
        prep = self.prepare()
        task, workspace, _ = self.create(prep)
        self.inspect(task)
        prepared = dict(self.frozen["prepared"], record_sha256="0" * 64)
        with self.assertRaisesRegex(PipelineError, "another custody record"):
            self.open(prep, task, workspace, frozen={"prepared": prepared, "prepared_sha256": pack_digest(prepared)})
        opened = self.open(prep, task, workspace)
        run = dict(opened["run"], record_sha256="0" * 64)
        done = copy.deepcopy(task)
        raw = json.dumps(done).encode("utf-8")
        with self.assertRaisesRegex(PipelineError, "another custody record"):
            pipeline.review_history(prep["record"], prep["record_sha256"], run, pack_digest(run), task_raw=raw,
                                    task_pin=sha(raw), verifier_bytes=VERIFIER,
                                    transition_dir=self.state / "transitions", attempt_dir=self.state / "attempts",
                                    finish_sha256="0" * 64, context_bytes=b"x", final={"a": b"b"})

    def test_history_review_refuses_wrong_finish_context_final_or_task(self):
        prep, task, run, run_pin, hist, args = self.full_chain()
        raw = args["task_raw"]

        def review(**changes):
            kw = dict(task_raw=raw, task_pin=sha(raw), verifier_bytes=VERIFIER,
                      transition_dir=self.state / "transitions", attempt_dir=self.state / "attempts",
                      finish_sha256=self.finish_pin, context_bytes=args["context_bytes"], final=self.final)
            kw.update(changes)
            return pipeline.review_history(prep["record"], prep["record_sha256"], run, run_pin, **kw)
        self.assertEqual(review()["history_sha256"], hist["history_sha256"])
        for name, changes in (("finish", dict(finish_sha256="0" * 64)),
                              ("context", dict(context_bytes=b"other context\n")),
                              ("final", dict(final={**self.final, "docs/example.md": b"later\n"}))):
            with self.subTest(name), self.assertRaises(ScopeError):
                review(**changes)
        other = json.dumps(dict(task, id="t-20261207-000000-ffff")).encode("utf-8")
        with self.assertRaisesRegex(PipelineError, "another task"):
            review(task_raw=other, task_pin=sha(other))
        duplicated = b'{"status": "running", ' + raw[1:]
        with self.assertRaisesRegex(PipelineError, "strict JSON"):
            review(task_raw=duplicated, task_pin=sha(duplicated))

    def test_settle_statuses_distinguish_the_history_path(self):
        prep, task, run, run_pin, hist, args = self.full_chain()
        report = self.settle(prep, run, run_pin, args)
        self.assertEqual(report["status"], "settled_with_history_review_required")
        self.assertTrue(report["history_reviewed"])

    def test_private_digest_is_canonical_or_refused(self):
        with self.assertRaisesRegex(PipelineError, "canonical"):
            pipeline.private_digest({"x": float("nan")})
        with self.assertRaisesRegex(PipelineError, "canonical"):
            pipeline.private_digest({"x": object()})


if __name__ == "__main__":
    unittest.main()
