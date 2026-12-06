"""Cross-PR integration of actual G1 and G2 modules in a disposable fixture."""
import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest

from factory.inventory import capture
from factory.scope_audit import Scope, ScopeError, audit, manifest_digest
from factory.spec_review import prepare_review
from factory.spec_submission import check_submission
from factory.spec_create_guard import preflight, check_prepared
from factory.spec_plan_guard import check_plan
from factory.scope_plan import freeze_plan, review_pinned_task
from factory.scope_receipts import begin, finish
from factory.scope_inspect import record_inspect, review_inspected_task


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class HandoffIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp) / "source"
        self.root.mkdir()
        self.req = b"R1: Count words.\nR2: Reject bad input.\n"
        self.documents = {
            "spec.md": b"# Feature Specification: Word count\n- **FR-001**: Count words.\n- **FR-002**: Reject bad input.\n",
            "plan.md": b"# Plan\n## Summary\nImplement CLI.\n## Acceptance Commands\n- `python -B -m unittest`\n",
            "tasks.md": b"# Tasks\n## Phase 1: Build\n- [ ] T001 Implement src/count.py\n- [ ] T002 Test tests/test_count.py (depends on T001)\n",
        }
        self.prefix = "specs/word-count"
        for name, raw in self.documents.items():
            self.write(self.root, self.prefix + "/" + name, raw)
        self.write(self.root, "REQUIREMENTS.md", self.req)
        self.write(self.root, "src/count.py", b"def count(text): return 0\n")
        self.write(self.root, "README.md", b"Unchanged project documentation.\n")
        self.registration = {"requirements_sha256": sha(self.req), "source_ids": ["R1", "R2"],
                             "approved_commands": ["python -B -m unittest"],
                             "spec_prefix": self.prefix, "max_agent_turns": 12}
        self.coverage = {"R1": {"spec_ids": ["FR-001"], "task_ids": ["T001", "T002"]},
                         "R2": {"spec_ids": ["FR-002"], "task_ids": ["T002"]}}
        self.verifier = Path(self.temp) / "independent.py"
        self.verifier.write_bytes(b"# public test fixture, not a hidden checker\n")
        self.packet = prepare_review(requirements_bytes=self.req, documents=self.documents,
                                     registration=self.registration, coverage=self.coverage)
        self.before = capture(self.root)
        self.expected = {"packet_sha256": self.packet["packet_sha256"],
                         "draft_sha256": self.packet["draft_sha256"],
                         "inventory_sha256": self.before["inventory_sha256"],
                         "verifier_sha256": sha(self.verifier.read_bytes())}

    @staticmethod
    def write(root, relative, raw):
        p = root / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)

    def review(self, root):
        docs = {name: (root / self.prefix / name).read_bytes() for name in self.documents}
        return check_submission(requirements_bytes=(root / "REQUIREMENTS.md").read_bytes(),
                                documents=docs, registration=self.registration,
                                coverage=self.coverage, proposed_draft=self.packet["draft"],
                                verifier_bytes=self.verifier.read_bytes(),
                                capture=capture(root), expected=self.expected)

    def agents(self):
        return [s for s in self.packet["draft"]["steps"] if s["kind"] == "agent"]

    def test_real_capture_and_submission(self):
        result = self.review(self.root)
        self.assertEqual(result["status"], "review_required")
        self.assertFalse(result["submission_authorized"])
        self.assertEqual(self.before["inventory_sha256"],
                         manifest_digest(self.before["inventory"]))
        self.assertEqual(result["draft"], self.packet["draft"])

    def test_copy_baseline_matches_then_detects_drift(self):
        copied = Path(self.temp) / "workspace"
        shutil.copytree(self.root, copied)
        self.assertEqual(capture(copied)["inventory"], self.before["inventory"])
        self.review(copied)
        self.write(copied, "README.md", b"changed")
        with self.assertRaises(ValueError):
            self.review(copied)
        self.review(self.root)

    def test_document_and_verifier_drift(self):
        self.write(self.root, self.prefix + "/spec.md", self.documents["spec.md"] + b"\n")
        with self.assertRaises(ValueError):
            self.review(self.root)
        self.write(self.root, self.prefix + "/spec.md", self.documents["spec.md"])
        self.verifier.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.review(self.root)

    def test_actual_mapper_scope_and_sequential_changes(self):
        first, second = self.agents()
        self.assertEqual(first["allowed_files"], ["src/count.py"])
        self.assertEqual(second["allowed_files"], ["tests/test_count.py"])
        a = Scope.freeze(first["allowed_files"], self.before["inventory"])
        self.write(self.root, "src/count.py", b"def count(text): return len(text.split())\n")
        middle = capture(self.root)["inventory"]
        self.assertEqual(audit(a, self.before["inventory"], middle)["status"],
                         "net_changes_within_scope")
        b = Scope.freeze(second["allowed_files"], middle)
        self.write(self.root, "tests/test_count.py", b"# test fixture\n")
        after = capture(self.root)["inventory"]
        self.assertEqual(audit(b, middle, after)["status"], "net_changes_within_scope")
        # Scope baseline must be refreshed at each step, not frozen once for the entire build.
        with self.assertRaises(ScopeError):
            audit(a, middle, after)

    def test_scope_detects_protected_project_document_edit(self):
        first = self.agents()[0]
        scope = Scope.freeze(first["allowed_files"], self.before["inventory"])
        self.write(self.root, "src/count.py", b"updated")
        self.write(self.root, self.prefix + "/tasks.md", b"changed outside scope")
        report = audit(scope, self.before["inventory"], capture(self.root)["inventory"])
        self.assertEqual(report["status"], "scope_violation")
        self.assertIn(self.prefix + "/tasks.md", report["violations"])

    def test_scope_detects_deletion_and_unlisted_file(self):
        first = self.agents()[0]
        scope = Scope.freeze(first["allowed_files"], self.before["inventory"])
        (self.root / "README.md").unlink()
        self.write(self.root, "unexpected.py", b"extra")
        report = audit(scope, self.before["inventory"], capture(self.root)["inventory"])
        self.assertEqual(report["violations"], ["README.md", "unexpected.py"])

    def runtime_create(self):
        # A fresh interpreter is necessary: paths.STATE is bound on import.
        # This creates a disposable queued fixture, never starts its runner.
        import json
        import os
        import subprocess
        import sys
        state = Path(self.temp) / "test-state"
        script = """
import json
import os
from pathlib import Path
from hermeslab import paths, tasks
data = json.loads(input())
assert paths.STATE == Path(os.environ["HERMESLAB_STATE"])
assert tasks.TASKS.is_relative_to(paths.STATE)
assert tasks.HELD_OUT == paths.STATE.parent / (paths.STATE.name + "-held-out")
d = data["draft"]
task = tasks.create(d["objective"], d["workflow"], d["steps"],
                    mode=d["mode"], source=data["source"],
                    acceptance=d["acceptance"], criteria=d["criteria"],
                    permissions=d["permissions"], verifier_script=data["verifier"])
print(json.dumps({"task": task, "baseline": str(tasks.TASKS / task["id"] / "baseline"),
                  "verifier": str(tasks.verifier_path(task["id"]))}))
"""
        payload = {"draft": self.packet["draft"], "source": str(self.root),
                   "verifier": str(self.verifier)}
        env = {**os.environ, "HERMESLAB_STATE": str(state),
               "PYTHONDONTWRITEBYTECODE": "1"}
        run = subprocess.run([sys.executable, "-B", "-c", script],
                             input=json.dumps(payload), text=True,
                             capture_output=True, env=env, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        created = json.loads(run.stdout)
        self.assertTrue(Path(created["task"]["workspace"]).is_relative_to(state))
        self.assertTrue(Path(created["baseline"]).is_relative_to(state))
        self.assertTrue(Path(created["verifier"]).is_relative_to(
            state.parent / (state.name + "-held-out")))
        return created

    def test_actual_task_create_copies_reviewed_fixture(self):
        self.review(self.root)
        created = self.runtime_create()
        task = created["task"]
        self.assertEqual(task["status"], "queued")
        self.assertIsNone(task["runner"])
        self.assertEqual(task["mode"], "supervised")
        self.assertEqual(task["independent_check"]["sha256"], self.expected["verifier_sha256"])
        self.assertEqual(sha(Path(created["verifier"]).read_bytes()),
                         self.expected["verifier_sha256"])
        self.assertEqual(capture(task["workspace"])["inventory"], self.before["inventory"])
        self.assertEqual(capture(created["baseline"])["inventory"], self.before["inventory"])
        self.review(Path(task["workspace"]))
        self.review(Path(created["baseline"]))
        agents = [s for s in task["steps"] if s["kind"] == "agent"]
        self.assertEqual(agents, self.agents())
        gates = [s for s in task["steps"] if s.get("independent_check")]
        self.assertEqual(len(gates), 1)
        self.assertEqual(task["steps"][-1]["depends_on"], [gates[0]["id"]])
        self.assertTrue(all(s["status"] == "pending" for s in task["steps"]))
        self.assertFalse(task["permissions"]["network"])
        self.assertFalse(task["permissions"]["apply_to_source"])

    def test_actual_task_create_filtered_copy_is_not_full_inventory(self):
        # Current task.create intentionally skips .git. G1's full inventory
        # must not be silently reinterpreted as that filtered copy.
        self.write(self.root, ".git/fixture.txt", b"synthetic metadata")
        self.expected["inventory_sha256"] = capture(self.root)["inventory_sha256"]
        self.review(self.root)
        created = self.runtime_create()
        for root in (created["task"]["workspace"], created["baseline"]):
            self.assertNotIn(".git/fixture.txt", capture(root)["inventory"])
            with self.assertRaises(ValueError):
                self.review(Path(root))

    def test_actual_task_create_verifier_changed_after_review(self):
        self.review(self.root)
        self.verifier.write_bytes(b"# changed after review\n")
        created = self.runtime_create()
        # Characterization: current create pins the bytes it reads, not the
        # separately reviewed pin. A real submit guard must refuse this drift
        # before publishing/running an authorized task.
        self.assertNotEqual(created["task"]["independent_check"]["sha256"],
                            self.expected["verifier_sha256"])
        self.assertEqual(sha(Path(created["verifier"]).read_bytes()),
                         created["task"]["independent_check"]["sha256"])
        with self.assertRaises(ValueError):
            self.review(self.root)

    def guard_inputs(self):
        return {"requirements_bytes": (self.root / "REQUIREMENTS.md").read_bytes(),
                "documents": {name: (self.root / self.prefix / name).read_bytes()
                              for name in self.documents},
                "registration": self.registration, "coverage": self.coverage,
                "proposed_draft": self.packet["draft"],
                "verifier_bytes": self.verifier.read_bytes(),
                "expected": self.expected, "source_capture": capture(self.root)}

    def prepared_inputs(self, created):
        import json
        # Read the actual persisted task payload rather than only the return value.
        task = created["task"]
        path = Path(task["workspace"]).parent / "task.json"
        persisted = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(persisted, task)
        return {**self.guard_inputs(),
                "workspace_capture": capture(task["workspace"]),
                "baseline_capture": capture(created["baseline"]),
                "prepared_task": persisted,
                "pinned_verifier_bytes": Path(created["verifier"]).read_bytes()}

    def test_real_prepared_guard_accepts_exact_fixture_for_review_only(self):
        result = preflight(**self.guard_inputs())
        self.assertFalse(result["submission_authorized"])
        created = self.runtime_create()
        checked = check_prepared(**self.prepared_inputs(created))
        self.assertEqual(checked["prepared_consistency"], "matched")
        self.assertFalse(checked["publication_authorized"])

    def test_real_preflight_refuses_copy_excluded_source_even_if_reviewed(self):
        self.write(self.root, ".git/fixture.txt", b"excluded by runtime")
        self.expected["inventory_sha256"] = capture(self.root)["inventory_sha256"]
        self.review(self.root)  # Earlier guard alone cannot detect policy mismatch.
        with self.assertRaisesRegex(ValueError, "excluded directory"):
            preflight(**self.guard_inputs())

    def test_real_prepared_guard_rejects_checker_changed_during_creation(self):
        self.review(self.root)
        self.verifier.write_bytes(b"# changed between review and creation\n")
        created = self.runtime_create()
        self.assertNotEqual(created["task"]["independent_check"]["sha256"],
                            self.expected["verifier_sha256"])
        # Restore approved original source verifier: the staged copy is still wrong.
        self.verifier.write_bytes(b"# public test fixture, not a hidden checker\n")
        self.review(self.root)
        with self.assertRaisesRegex(ValueError, "prepared verifier differs"):
            check_prepared(**self.prepared_inputs(created))

    def test_real_prepared_guard_rejects_workspace_and_baseline_drift(self):
        created = self.runtime_create()
        for location in (created["task"]["workspace"], created["baseline"]):
            target = Path(location) / "README.md"
            previous = target.read_bytes()
            target.write_bytes(previous + b"changed")
            with self.subTest(location=location), self.assertRaises(ValueError):
                check_prepared(**self.prepared_inputs(created))
            target.write_bytes(previous)
        self.assertEqual(check_prepared(**self.prepared_inputs(created))["prepared_consistency"],
                         "matched")

    def test_real_prepared_guard_rejects_persisted_gate_and_permission_drift(self):
        import json
        created = self.runtime_create()
        task_path = Path(created["task"]["workspace"]).parent / "task.json"
        for change in ("preapproved", "network", "missing_independent_gate"):
            args = self.prepared_inputs(created)
            payload = args["prepared_task"]
            if change == "preapproved":
                payload["approved_gates"] = ["decomposition"]
            elif change == "network":
                payload["permissions"]["network"] = True
            else:
                payload["steps"] = self.packet["draft"]["steps"]
            task_path.write_text(json.dumps(payload), encoding="utf-8")
            args["prepared_task"] = json.loads(task_path.read_text(encoding="utf-8"))
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_prepared(**args)
            task_path.write_text(json.dumps(created["task"]), encoding="utf-8")

    def recovery_fixture(self):
        import copy
        created = self.runtime_create()
        prepared = self.prepared_inputs(created)
        self.assertEqual(check_prepared(**prepared)["prepared_consistency"], "matched")
        task = copy.deepcopy(prepared["prepared_task"])
        verifier = prepared["pinned_verifier_bytes"]
        initial = prepared["baseline_capture"]["inventory_sha256"]
        pin = freeze_plan(task, initial_sha256=initial, verifier_bytes=verifier)
        directory = Path(self.temp) / "scope-receipts"
        directory.mkdir()
        expected = {"draft_sha256": self.expected["draft_sha256"],
                    "verifier_sha256": self.expected["verifier_sha256"],
                    "task_id": task["id"], "source": task["source"],
                    "workspace": task["workspace"]}
        return created, task, verifier, initial, pin, directory, expected

    def plan_check(self, task, verifier, expected):
        return check_plan(task=task, reviewed_draft=self.packet["draft"],
                          expected=expected, verifier_bytes=verifier)

    def test_combined_recovery_pins_on_created_task_and_real_receipts(self):
        created, task, verifier, initial, pin, directory, expected = self.recovery_fixture()
        workspace = Path(task["workspace"])
        self.assertFalse(self.plan_check(task, verifier, expected)["resume_authorized"])
        report = review_pinned_task(task, directory, expected_plan_sha256=pin,
                                    initial_sha256=initial, verifier_bytes=verifier,
                                    expected=[], current=capture(workspace)["inventory"])
        self.assertFalse(report["resume_authorized"])
        # Synthetic coordinator progression: deliberately no inspect-side write
        # here; the next test characterizes the actual inspect transition.
        task.update(status="interrupted", approved_gates=["decomposition"])
        task["steps"][0].update(status="done", attempts=1, result={})
        step = next(s for s in task["steps"] if s["kind"] == "agent")
        key = {"task_id": task["id"], "step_id": step["id"], "attempt": 1}
        start = begin(directory, **key, allowed_files=step["allowed_files"],
                      before=capture(workspace)["inventory"])
        self.write(workspace, "src/count.py", b"def count(text): return len(text.split())\n")
        after = capture(workspace)["inventory"]
        end = finish(directory, **key, start_sha256=start, after=after, outcome="completed")
        step.update(status="done", attempts=1, result={})
        history = [{"step_id": step["id"], "attempt": 1, "start_sha256": start,
                    "finish_sha256": end}]
        self.assertFalse(self.plan_check(task, verifier, expected)["resume_authorized"])
        report = review_pinned_task(task, directory, expected_plan_sha256=pin,
                                    initial_sha256=initial, verifier_bytes=verifier,
                                    expected=history, current=after)
        self.assertEqual(report["settled_scoped_steps"], [step["id"]])
        self.assertFalse(report["resume_authorized"])
        self.assertFalse(report["execution_authorized"])
        step["instructions"] = "Unreviewed instruction"
        with self.assertRaises(ValueError):
            self.plan_check(task, verifier, expected)
        with self.assertRaises(ScopeError):
            review_pinned_task(task, directory, expected_plan_sha256=pin,
                               initial_sha256=initial, verifier_bytes=verifier,
                               expected=history, current=after)

    def test_actual_inspect_transition_requires_separate_inventory_binding(self):
        import json
        import os
        import subprocess
        import sys
        created, task, verifier, initial, pin, directory, expected = self.recovery_fixture()
        state = Path(self.temp) / "test-state"
        script = """
import json
import os
from pathlib import Path
from hermeslab import paths, tasks, runner
assert paths.STATE == Path(os.environ["HERMESLAB_STATE"])
t = tasks.load(input())
s = t["steps"][0]
assert s["kind"] == "inspect"
ok, result = runner.do_inspect(t, s, lambda _: None)
assert ok
print(json.dumps(result))
"""
        run = subprocess.run([sys.executable, "-B", "-c", script],
                             input=task["id"] + "\n", text=True, capture_output=True,
                             env={**os.environ, "HERMESLAB_STATE": str(state),
                                  "PYTHONDONTWRITEBYTECODE": "1"}, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        task["steps"][0].update(status="done", attempts=1, result=json.loads(run.stdout))
        task["status"] = "interrupted"
        self.plan_check(task, verifier, expected)
        current = capture(task["workspace"])["inventory"]
        self.assertEqual(set(current) - set(self.before["inventory"]), {".hermeslab/context.md"})
        self.assertNotEqual(manifest_digest(current), initial)
        # Actual deterministic inspect writes context before the first agent.
        # The strict history must refuse this gap; do not silently rebaseline.
        with self.assertRaisesRegex(ScopeError, "current inventory differs from history"):
            review_pinned_task(task, directory, expected_plan_sha256=pin,
                               initial_sha256=initial, verifier_bytes=verifier,
                               expected=[], current=current)

        # Now use the actual narrowly scoped coordinator receipt. This is an
        # independently retained snapshot in the fixture, not a rebaseline.
        transition_dir = Path(self.temp) / "inspect-receipts"
        transition_dir.mkdir()
        context_bytes = (Path(task["workspace"]) / ".hermeslab/context.md").read_bytes()
        inspect_pin = record_inspect(task, transition_dir,
                                     expected_plan_sha256=pin, initial_sha256=initial,
                                     verifier_bytes=verifier, before=self.before["inventory"],
                                     after=current, context_bytes=context_bytes)
        def review_inspect(history, inventory):
            return review_inspected_task(task, transition_dir, directory,
                                         expected_plan_sha256=pin, initial_sha256=initial,
                                         verifier_bytes=verifier, inspect_sha256=inspect_pin,
                                         context_bytes=context_bytes, expected=history,
                                         current=inventory)
        report = review_inspect([], current)
        self.assertEqual(report["inspect_status"], "initial_transition_matched")
        self.assertFalse(report["execution_authorized"])
        task["approved_gates"] = ["decomposition"]
        step = next(s for s in task["steps"] if s["kind"] == "agent")
        key = {"task_id": task["id"], "step_id": step["id"], "attempt": 1}
        start = begin(directory, **key, allowed_files=step["allowed_files"], before=current)
        self.write(Path(task["workspace"]), "src/count.py", b"def count(text): return len(text.split())\n")
        after = capture(task["workspace"])["inventory"]
        end = finish(directory, **key, start_sha256=start, after=after, outcome="completed")
        step.update(status="done", attempts=1, result={})
        history = [{"step_id": step["id"], "attempt": 1, "start_sha256": start, "finish_sha256": end}]
        self.assertEqual(review_inspect(history, after)["settled_scoped_steps"], [step["id"]])
        self.write(Path(task["workspace"]), ".hermeslab/context.md", b"modified protected context")
        with self.assertRaises(ScopeError):
            review_inspect(history, capture(task["workspace"])["inventory"])

    def create_failure_observation(self, failure):
        # Characterization only: call actual create with a deterministic fault
        # in a fresh temporary state. Never launch or recover the fixture task.
        import json
        import os
        import subprocess
        import sys
        state = Path(self.temp) / "test-state"
        script = """
import json
import os
from pathlib import Path
from unittest.mock import patch
from hermeslab import paths, tasks
assert paths.STATE == Path(os.environ["HERMESLAB_STATE"])
assert tasks.TASKS.is_relative_to(paths.STATE)
assert tasks.HELD_OUT == paths.STATE.parent / (paths.STATE.name + "-held-out")
data = json.loads(input())
d = data["draft"]
try:
    with patch.object(tasks, data["failure"], side_effect=OSError("fixture injected fault")):
        tasks.create(d["objective"], d["workflow"], d["steps"], mode=d["mode"],
                     source=data["source"], acceptance=d["acceptance"],
                     criteria=d["criteria"], permissions=d["permissions"],
                     verifier_script=data["verifier"])
except OSError as exc:
    assert str(exc) == "fixture injected fault"
else:
    raise AssertionError("expected create failure")
visible = tasks.all_tasks()
assert len(visible) == 1
t = tasks.load(visible[0]["id"])
directory = tasks.TASKS / t["id"]
print(json.dumps({"task": t, "baseline_exists": (directory / "baseline").is_dir(),
                  "event_exists": (directory / "events.jsonl").exists(),
                  "verifier_exists": tasks.verifier_path(t["id"]).is_file()}))
"""
        payload = {"draft": self.packet["draft"], "source": str(self.root),
                   "verifier": str(self.verifier), "failure": failure}
        run = subprocess.run([sys.executable, "-B", "-c", script],
                             input=json.dumps(payload), text=True, capture_output=True,
                             env={**os.environ, "HERMESLAB_STATE": str(state),
                                  "PYTHONDONTWRITEBYTECODE": "1"}, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_current_create_snapshot_failure_leaves_visible_queued_task(self):
        observation = self.create_failure_observation("snapshot")
        self.assertEqual(observation["task"]["status"], "queued")
        self.assertIsNone(observation["task"]["runner"])
        self.assertFalse(observation["baseline_exists"])
        self.assertFalse(observation["event_exists"])
        self.assertTrue(observation["verifier_exists"])

    def test_current_create_event_failure_leaves_visible_queued_task(self):
        observation = self.create_failure_observation("event")
        self.assertEqual(observation["task"]["status"], "queued")
        self.assertTrue(observation["baseline_exists"])
        self.assertFalse(observation["event_exists"])
        self.assertTrue(observation["verifier_exists"])

    def native_verify(self, created, independent=False):
        import json
        import os
        import subprocess
        import sys
        state = Path(self.temp) / "test-state"
        script = """
import json
import os
from pathlib import Path
from hermeslab import paths, tasks, runner
assert paths.STATE == Path(os.environ["HERMESLAB_STATE"])
data = json.loads(input())
t = tasks.load(data["id"])
s = next(s for s in t["steps"] if s["kind"] == "verify"
         and bool(s.get("independent_check")) == data["independent"])
s.update(status="running", attempts=1)
ok, result = runner.do_verify(t, s, lambda _: None)
s.update(status="done" if ok else "failed", result=result)
print(json.dumps({"ok": ok, "result": result,
                  "runtime_candidate_sha256": tasks.candidate_digest(Path(t["workspace"])),
                  "reviewed_candidate_matches": tasks.reviewed_candidate_matches(t)}))
"""
        run = subprocess.run([sys.executable, "-B", "-c", script],
                             input=json.dumps({"id": created["task"]["id"],
                                               "independent": independent}),
                             text=True, capture_output=True,
                             env={**os.environ, "HERMESLAB_STATE": str(state),
                                  "PYTHONDONTWRITEBYTECODE": "1"}, timeout=45)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_native_public_verification_success_does_not_prove_unchanged_candidate(self):
        # Trusted synthetic public test intentionally writes a benign file.
        # No candidate-provided executable or external command is used here.
        self.write(self.root, "test_fixture.py", b"import unittest\nfrom pathlib import Path\n"
                   b"class Fixture(unittest.TestCase):\n"
                   b"    def test_write(self):\n"
                   b"        Path('README.md').write_text('changed by public test', encoding='utf-8')\n"
                   b"        self.assertTrue(True)\n")
        self.expected["inventory_sha256"] = capture(self.root)["inventory_sha256"]
        self.review(self.root)
        created = self.runtime_create()
        ws = Path(created["task"]["workspace"])
        before = capture(ws)["inventory"]
        result = self.native_verify(created)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["result"]["all_passed"])
        after = capture(ws)["inventory"]
        self.assertEqual(set(before), set(after))
        self.assertNotEqual(before["README.md"], after["README.md"])
        self.assertEqual((self.root / "README.md").read_bytes(), b"Unchanged project documentation.\n")
        directory = Path(self.temp) / "verify-history"
        directory.mkdir()
        # No scoped attempt authorized this change. Existing history fails closed.
        from factory.scope_history import check_history
        with self.assertRaisesRegex(ScopeError, "current inventory differs from history"):
            check_history(directory, task_id=created["task"]["id"], expected=[],
                          initial_sha256=manifest_digest(before), current=after)

    def test_native_independent_verification_digest_excludes_protected_context(self):
        # Use an actual tiny independently supplied assertion, not a fabricated verdict.
        self.verifier.write_bytes(b"from pathlib import Path\n"
                                  b"assert Path('src/count.py').read_text().startswith('def count')\n")
        self.expected["verifier_sha256"] = sha(self.verifier.read_bytes())
        self.review(self.root)
        created = self.runtime_create()
        ws = Path(created["task"]["workspace"])
        self.write(ws, ".hermeslab/context.md", b"reviewed context fixture")
        before = capture(ws)["inventory"]
        first = self.native_verify(created, independent=True)
        self.assertTrue(first["ok"], first)
        self.assertTrue(first["reviewed_candidate_matches"])
        self.assertEqual(capture(ws)["inventory"], before)
        self.write(ws, ".hermeslab/context.md", b"altered protected context")
        second = self.native_verify(created, independent=True)
        self.assertTrue(second["ok"], second)
        self.assertEqual(first["runtime_candidate_sha256"], second["runtime_candidate_sha256"])
        after = capture(ws)["inventory"]
        self.assertNotEqual(manifest_digest(before), manifest_digest(after))
        self.assertEqual(set(before), set(after))
        directory = Path(self.temp) / "verify-history"
        directory.mkdir()
        from factory.scope_history import check_history
        with self.assertRaisesRegex(ScopeError, "current inventory differs from history"):
            check_history(directory, task_id=created["task"]["id"], expected=[],
                          initial_sha256=manifest_digest(before), current=after)


if __name__ == "__main__":
    unittest.main()
