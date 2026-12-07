"""Lead-side self-development pipeline: one custody record from source capture to settlement review.

Composes the existing review-only steps of #104/#106/#108 (integrated in #110) in a fixed order, so that
each step's pins come from the one record produced before the live slot, never from the caller or from
the candidate's own outputs:

    prepare     pinned pack -> Git capture at the pack's own commit -> capture bound to the pack (revision and
                manifest) -> reviewed draft -> fresh staging -> staging review -> custody record
    check_copy  record -> the runtime's workspace/baseline copy checked against the record's pins
    settle      record -> baseline proven equal to the frozen source -> final task receipt review, and, with
                settlement evidence, the combined delivery/settlement review

The record holds pins only (no source bytes, no evaluator digest; the private reference is held as a hash
of its canonical form). The caller retains the record and its SHA-256 outside candidate custody and
passes both back; every entry point refuses a record whose pin differs.

With the #97 scope history, the chain also records the coordinator's inspect transition and the single
agent attempt, reviews the finished task's history and projects the full workspace inventory to
source-only delivery before settle:

    freeze_task      right after task creation, before any step runs: the copy review on the task's own
                     workspace and baseline, then the pristine static plan frozen into a prepared-task record
    open_attempt     at the supervised decomposition gate (inspect done, agent not started): the task must still
                     match the frozen plan; records the exact inspect transition and opens the agent-attempt
                     receipt; returns the run record and its pin
    close_attempt    after the task finishes: writes the agent-attempt finish receipt from the final inventory
    review_history   #97 finished-task review of the exact final task receipt bytes; returns a history pin that
                     binds those bytes, the run record and the report
    settle_projected the same receipt bytes and static plan required, scope projection of the full inventory to
                     source-only bytes, then settle

This is reviewer tooling, not a runner. It never creates, publishes, runs or applies a task, starts
inference, cleans up, or authorizes anything: every result carries submission/publication/promotion
authorization false. The live task between check_copy and settle (tasks create/run through the managed
launcher) stays with the owner-authorized operator, including approving the decomposition gate after
open_attempt. Not covered: task-lock and workspace custody, authenticated receipts, physical cleanup,
Release A/T0 acceptance, retry histories (the history profile admits one agent attempt).
"""
import hashlib
import json
import re
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT, ROOT / "benchmarks" / "selfdev_taskpack", ROOT / "benchmarks" / "selfdev_git_export",
           ROOT / "benchmarks" / "selfdev_settlement"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from taskpack import pack_digest, sha  # noqa: E402
from delivery import read_json as strict_json  # noqa: E402
from draft import build_reviewed_draft  # noqa: E402
from export import capture as git_capture  # noqa: E402
from materialize import stage  # noqa: E402
from runtime_handoff import review_staging, review_prepared_copy  # noqa: E402
from task_receipt import review_task_receipt  # noqa: E402
from composition import review_completed_slot  # noqa: E402
from scope_projection import CONTEXT, project  # noqa: E402
from factory.scope_audit import manifest_digest  # noqa: E402
from factory.scope_plan import STEP_STATIC, freeze_plan, plan_digest  # noqa: E402
from factory.scope_inspect import record_inspect, review_inspected_task  # noqa: E402
from factory.scope_receipts import begin, finish  # noqa: E402
from hermeslab.workflows import with_independent_check  # noqa: E402
from hermeslab import tasks as native_tasks  # noqa: E402

RECORD_SCHEMA = "athena.selfdev-custody-record.v1"
PREPARED_SCHEMA = "athena.selfdev-prepared-task.v1"
RUN_SCHEMA = "athena.selfdev-run-record.v1"
HISTORY_SCHEMA = "athena.selfdev-history-binding.v1"
TASK_ID = re.compile(r"t-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}")  # as hermeslab.tasks.task_dir
DRAFT_TASK_FIELDS = ("objective", "workflow", "mode", "acceptance", "criteria", "permissions")
POLICY_KEYS = {"source_paths", "writable_paths", "check_ids", "max_agent_turns"}
SETTLEMENT_KEYS = {"session_raw", "session_pin", "observer_raw", "observer_pin", "receipt_path"}
HEX64 = set("0123456789abcdef")


class PipelineError(ValueError):
    """A binding between pipeline steps failed. Nothing after the failing step ran."""


def require(ok, message):
    if not ok:
        raise PipelineError(message)


def _is_sha(value):
    return isinstance(value, str) and len(value) == 64 and set(value) <= HEX64


def private_digest(private_reference):
    """SHA-256 of the canonical private reference, so the record never holds the evaluator pin itself."""
    require(isinstance(private_reference, dict), "private reference must be a dict")
    try:
        text = json.dumps(private_reference, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        raise PipelineError("private reference is not canonical JSON") from None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def record_digest(record):
    return pack_digest(record)


def _check_record(record, record_sha256):
    require(isinstance(record, dict) and record.get("schema") == RECORD_SCHEMA, "not a custody record")
    require(_is_sha(record_sha256) and record_digest(record) == record_sha256,
            "custody record differs from its retained pin")


def prepare(pack, *, expected_pack_sha256, policy, check_registry, expected_registry_sha256,
            private_reference, repo, git, scratch_parent, capture=git_capture):
    """Capture, bind, draft and stage one reviewed task pack. Returns the custody record and its pin.

    policy: the reviewer's independently approved {"source_paths", "writable_paths", "check_ids",
    "max_agent_turns"}. The pack pin is checked before Git is queried; the capture is bound to the pack's
    own base commit and source manifest before anything is written; staging happens last.
    """
    require(isinstance(pack, dict) and _is_sha(expected_pack_sha256)
            and pack_digest(pack) == expected_pack_sha256, "task pack differs from its reviewed pin")
    require(isinstance(policy, dict) and set(policy) == POLICY_KEYS, "policy must name exactly "
            + ", ".join(sorted(POLICY_KEYS)))
    manifest = pack.get("source_sha256")
    require(isinstance(manifest, dict) and manifest, "pack has no source manifest")
    require(sorted(policy["source_paths"]) == sorted(manifest),
            "approved source paths differ from the pack's source manifest")
    base_sha = pack.get("base_sha")

    exported = capture(repo, git, base_sha, sorted(manifest))
    # The binding the integration contract did in its test: the capture must be of the pack's own
    # revision and reproduce the pack's own manifest. Never derive expectations from the capture.
    require(isinstance(exported, dict) and isinstance(exported.get("receipt"), dict)
            and exported["receipt"].get("base_sha") == base_sha, "source capture revision differs from the pack")
    require(exported.get("source_sha256") == manifest, "source capture differs from the pack's manifest")
    require(_is_sha(exported.get("receipt_sha256")), "source capture has no receipt pin")
    receipt_sha256 = exported["receipt_sha256"]

    reviewed = build_reviewed_draft(
        pack, exported["files"], expected_pack_sha256=expected_pack_sha256,
        allowed_source_paths=list(policy["source_paths"]), allowed_writable_paths=list(policy["writable_paths"]),
        allowed_check_ids=list(policy["check_ids"]), private_reference=private_reference,
        check_registry=check_registry, expected_registry_sha256=expected_registry_sha256,
        max_agent_turns=policy["max_agent_turns"])

    staged = stage(exported, scratch_parent, expected_commit=base_sha, expected_manifest=manifest,
                   expected_receipt_sha256=receipt_sha256)
    review_staging(staged, expected_root=staged["source_root"], expected_commit=base_sha,
                   expected_manifest=manifest, expected_receipt_sha256=receipt_sha256)

    record = {
        "schema": RECORD_SCHEMA,
        "pack_sha256": expected_pack_sha256,
        "registry_sha256": expected_registry_sha256,
        "draft_sha256": reviewed["draft_sha256"],
        "private_reference_sha256": private_digest(private_reference),
        "base_sha": base_sha,
        "source_sha256": dict(manifest),
        "source_receipt_sha256": receipt_sha256,
        "stage_root": staged["source_root"],
        "policy": {k: (sorted(v) if isinstance(v, list) else v) for k, v in policy.items()},
    }
    return {"status": "prepared_review_required", "record": record, "record_sha256": record_digest(record),
            "draft": reviewed["draft"], "staged": staged, "submission_authorized": False,
            "remaining": ["owner authorization of the live slot (Release A/T0)",
                          "task creation from the draft through the managed launcher, then check_copy "
                          "(freeze_task with the #97 history)",
                          "independent retention of the record and its pin outside candidate custody"]}


def check_copy(record, record_sha256, staged, *, workspace_root, baseline_root):
    """After the runtime copies the stage into a task workspace and baseline, check both against the record."""
    _check_record(record, record_sha256)
    report = review_prepared_copy(staged, expected_root=record["stage_root"], expected_commit=record["base_sha"],
                                  expected_manifest=record["source_sha256"],
                                  expected_receipt_sha256=record["source_receipt_sha256"],
                                  workspace_root=workspace_root, baseline_root=baseline_root)
    return {**report, "record_sha256": record_sha256}


def settle(record, record_sha256, pack, draft, private_reference, *, baseline, candidate,
           candidate_inventory_sha256, runtime_candidate_sha256, task_raw, task_pin, task_id,
           python_executable, delivery_artifacts, delivery_pins, settlement=None):
    """Review a finished task against the record. baseline/candidate: {path: bytes} observed by the reviewer.

    candidate_inventory_sha256 and runtime_candidate_sha256 must be observed from the same quiescent
    workspace by the reviewer, not taken from the candidate. With settlement (session/observer bytes and
    pins, receipt path) the combined delivery/settlement review runs; otherwise only the receipt review.
    """
    _check_record(record, record_sha256)
    require(pack_digest(pack) == record["pack_sha256"], "task pack differs from the record")
    require(isinstance(draft, dict) and pack_digest(draft) == record["draft_sha256"], "draft differs from the record")
    require(private_digest(private_reference) == record["private_reference_sha256"],
            "private reference differs from the record")
    require(isinstance(baseline, dict) and {p: sha(b) for p, b in baseline.items()} == record["source_sha256"],
            "baseline differs from the frozen source")
    policy = record["policy"]
    options = dict(
        pack_options=dict(expected_pack_sha256=record["pack_sha256"],
                          allowed_source_paths=list(policy["source_paths"]),
                          allowed_writable_paths=list(policy["writable_paths"]),
                          allowed_check_ids=list(policy["check_ids"]), private_reference=private_reference),
        draft=draft, expected_draft_sha256=record["draft_sha256"],
        expected_candidate_inventory_sha256=candidate_inventory_sha256,
        runtime_candidate_sha256=runtime_candidate_sha256,
        expected_python_executable=python_executable,
        delivery_artifacts=delivery_artifacts, delivery_pins=delivery_pins)
    if settlement is None:
        report = review_task_receipt(pack, baseline, candidate, task_raw=task_raw, task_pin=task_pin,
                                     expected_task_id=task_id, **options)
    else:
        require(isinstance(settlement, dict) and set(settlement) == SETTLEMENT_KEYS,
                "settlement evidence must name exactly " + ", ".join(sorted(SETTLEMENT_KEYS)))
        report = review_completed_slot(pack, baseline, candidate, task_raw=task_raw, task_pin=task_pin,
                                       expected_task_id=task_id, session_raw=settlement["session_raw"],
                                       session_pin=settlement["session_pin"],
                                       observer_raw=settlement["observer_raw"],
                                       observer_pin=settlement["observer_pin"],
                                       expected_receipt_path=settlement["receipt_path"], delivery_options=options)
    require(report.get("promotion_authorized") is False and report.get("cleanup_verified") is False,
            "a reviewer returned authority it must not grant")
    return {"status": "settled_review_required", "record_sha256": record_sha256, "task_id": task_id,
            "review": report, "settlement_reviewed": settlement is not None, "history_reviewed": False,
            "promotion_authorized": False, "cleanup_verified": False, "execution_authorized": False,
            "unresolved": ["#97 pre-delivery history review and full-inventory scope projection",
                           "authenticated receipts, task-lock and workspace custody",
                           "physical cleanup verification and independent reviewer verdict",
                           "owner promotion decision"]}


# --- #97 scope history: inspect transition, single agent attempt, finished-task review, projection ---

def _hashes(files, label):
    require(isinstance(files, dict) and bool(files)
            and all(isinstance(p, str) and type(b) is bytes for p, b in files.items()),
            f"{label} must map paths to bytes")
    return {p: sha(b) for p, b in files.items()}


def _check_run(record, record_sha256, run, run_sha256, task_id):
    _check_record(record, record_sha256)
    require(isinstance(run, dict) and run.get("schema") == RUN_SCHEMA and _is_sha(run_sha256)
            and pack_digest(run) == run_sha256, "run record differs from its retained pin")
    require(run.get("record_sha256") == record_sha256, "run record belongs to another custody record")
    require(isinstance(task_id, str) and run.get("task_id") == task_id, "run record belongs to another task")


def _disjoint(a, b):
    a, b = Path(a).resolve(), Path(b).resolve()
    return a != b and a not in b.parents and b not in a.parents


def _receipt_dir(run, key, given):
    require(isinstance(given, (str, Path)) and str(Path(given).resolve()) == run.get(key),
            f"{key} differs from the run record")
    return Path(run[key])


def _static_steps(steps):
    return [{k: v for k, v in s.items() if k in STEP_STATIC} for s in steps]


def _check_prepared(record, record_sha256, prepared, prepared_sha256, task_id):
    _check_record(record, record_sha256)
    require(isinstance(prepared, dict) and prepared.get("schema") == PREPARED_SCHEMA and _is_sha(prepared_sha256)
            and pack_digest(prepared) == prepared_sha256, "prepared-task record differs from its retained pin")
    require(prepared.get("record_sha256") == record_sha256, "prepared task belongs to another custody record")
    require(prepared.get("task_id") == task_id, "prepared task record belongs to another task")


def freeze_task(record, record_sha256, staged, task, draft, private_reference, *, verifier_bytes):
    """Right after task creation, before any step runs: bind the created task to the custody record.

    The copy review runs here, on the native task directory (hermeslab.tasks.TASKS/<id>/workspace and
    baseline, the directories native delivery reads); task.workspace must be that workspace, so the review
    cannot be skipped or pointed at another root, even one with the same task id and identical bytes. The task must be the reviewed draft with its independent check, sourced from the record's
    stage, with one agent step limited to one attempt, and pristine (queued, no runner, no gate, every step
    pending with zero attempts). Returns the prepared-task record and its pin: the frozen static plan
    (identity, source, workspace, source_copy, steps) and the copy review. Retain both outside candidate custody.
    """
    _check_record(record, record_sha256)
    require(isinstance(draft, dict) and pack_digest(draft) == record["draft_sha256"], "draft differs from the record")
    require(private_digest(private_reference) == record["private_reference_sha256"],
            "private reference differs from the record")
    require(type(verifier_bytes) is bytes and sha(verifier_bytes) == private_reference.get("evaluator_sha256"),
            "verifier bytes differ from the private evaluator pin")
    require(isinstance(task, dict) and all(task.get(k) == draft[k] for k in DRAFT_TASK_FIELDS)
            and _static_steps(task.get("steps") or []) == _static_steps(with_independent_check(draft["steps"])),
            "task is not the reviewed draft with its independent check")
    agents = [s for s in task["steps"] if s.get("kind") == "agent"]
    require(len(agents) == 1 and agents[0].get("max_attempts") == 1
            and task["permissions"].get("max_attempts") == 1,
            "the history profile admits exactly one agent step with one attempt")
    require(sorted(agents[0].get("allowed_files") or []) == record["policy"]["writable_paths"],
            "agent scope differs from the record")
    # Exact strings as tasks.create writes them, not anything that resolves to them: a relative path or a
    # junction alias would be frozen into the plan and could be retargeted after the copy review.
    require(isinstance(task.get("source"), str) and task["source"] == str(Path(record["stage_root"]).resolve()),
            "task source is not the record's stage")
    require(isinstance(task.get("id"), str) and TASK_ID.fullmatch(task["id"]), "invalid task id")
    tasks_root = Path(native_tasks.TASKS)
    require(tasks_root.is_absolute(), "native task root is not absolute")
    workspace = tasks_root / task["id"] / "workspace"
    require(isinstance(task.get("workspace"), str) and task["workspace"] == str(workspace),
            "task workspace is not the native task directory")
    copy_report = check_copy(record, record_sha256, staged, workspace_root=workspace,
                             baseline_root=tasks_root / task["id"] / "baseline")
    initial = manifest_digest(record["source_sha256"])
    plan = freeze_plan(task, initial_sha256=initial, verifier_bytes=verifier_bytes)
    prepared = {"schema": PREPARED_SCHEMA, "record_sha256": record_sha256, "task_id": task["id"],
                "plan_sha256": plan, "initial_sha256": initial, "agent_step": agents[0]["id"],
                "tasks_root": str(tasks_root.resolve()),
                "workspace_root": copy_report["workspace_root"], "baseline_root": copy_report["baseline_root"],
                "copy_sha256": pack_digest(copy_report)}
    return {"status": "frozen_review_required", "prepared": prepared, "prepared_sha256": pack_digest(prepared),
            "execution_authorized": False,
            "remaining": ["inspect, then open_attempt at the decomposition gate"]}


def open_attempt(record, record_sha256, prepared, prepared_sha256, task, *, verifier_bytes,
                 transition_dir, attempt_dir, after_inspect, context_bytes):
    """At the supervised decomposition gate: inspect done, agent not started, gate not yet approved.

    The task must still match the plan frozen by freeze_task (same task, source, workspace, copy and steps).
    after_inspect is the full workspace {path: bytes} observed by the reviewer at the gate. The original
    baseline is the record's frozen source, never the caller's. Writes the #97 inspect transition and the
    agent start receipt (write-once, outside the workspace) and returns the run record and its pin. The
    operator approves the gate afterwards.
    """
    require(isinstance(task, dict), "task required")
    _check_prepared(record, record_sha256, prepared, prepared_sha256, task.get("id"))
    require(plan_digest(task, initial_sha256=prepared["initial_sha256"], verifier_bytes=verifier_bytes)
            == prepared["plan_sha256"], "task differs from the frozen plan")
    require(task.get("status") == "awaiting-approval" and task.get("awaiting_gate") == "decomposition"
            and "runner" in task and task["runner"] is None
            and "decomposition" not in (task.get("approved_gates") or []),
            "open the attempt at the unapproved decomposition gate with no runner")
    agent = next(s for s in task["steps"] if s.get("id") == prepared["agent_step"])
    dirs = {"transition_dir": Path(transition_dir), "attempt_dir": Path(attempt_dir)}
    task_root = Path(prepared["workspace_root"]).parent
    require(all(d.is_dir() for d in dirs.values()) and _disjoint(dirs["transition_dir"], dirs["attempt_dir"])
            and all(_disjoint(d, task_root) for d in dirs.values()),
            "receipt directories must be distinct, existing and outside the task directory")
    after = _hashes(after_inspect, "after_inspect")
    require(type(context_bytes) is bytes and after.get(CONTEXT) == sha(context_bytes),
            "context bytes differ from the observed workspace")
    plan, initial = prepared["plan_sha256"], prepared["initial_sha256"]
    inspect_pin = record_inspect(task, transition_dir, expected_plan_sha256=plan, initial_sha256=initial,
                                 verifier_bytes=verifier_bytes, before=dict(record["source_sha256"]),
                                 after=after, context_bytes=context_bytes)
    start_pin = begin(attempt_dir, task_id=task["id"], step_id=agent["id"], attempt=1,
                      allowed_files=list(agent["allowed_files"]), before=after)
    run = {"schema": RUN_SCHEMA, "record_sha256": record_sha256, "prepared_sha256": prepared_sha256,
           "task_id": task["id"], "agent_step": agent["id"], "plan_sha256": plan, "initial_sha256": initial,
           "inspect_sha256": inspect_pin, "context_sha256": sha(context_bytes), "start_sha256": start_pin,
           **{k: str(d.resolve()) for k, d in dirs.items()}}
    return {"status": "attempt_opened_review_required", "run": run, "run_sha256": pack_digest(run),
            "approval_authorized": False,
            "remaining": ["operator approval of the decomposition gate", "close_attempt after the task finishes"]}


def close_attempt(record, record_sha256, run, run_sha256, *, task_raw, task_pin, verifier_bytes, attempt_dir,
                  final):
    """After the task finished (done, no runner, agent step done once): write the agent finish receipt.

    task_raw is the published final task receipt under the reviewer's pin; it must still match the frozen
    plan. final is the settled full workspace {path: bytes}. The finish receipt records it; any change
    outside the agent's allowed files, including writes by later steps, makes the attempt ineligible."""
    task = _final_task(task_raw, task_pin)
    _check_run(record, record_sha256, run, run_sha256, task.get("id"))
    require(plan_digest(task, initial_sha256=run["initial_sha256"], verifier_bytes=verifier_bytes)
            == run["plan_sha256"], "final task static plan differs from the frozen plan")
    agent = next((s for s in task["steps"] if s.get("id") == run["agent_step"]), None)
    require(task.get("status") == "done" and task.get("runner") is None and agent is not None
            and agent.get("status") == "done" and type(agent.get("attempts")) is int and agent["attempts"] == 1,
            "close the attempt only after the task finished with one agent attempt")
    return finish(_receipt_dir(run, "attempt_dir", attempt_dir), task_id=run["task_id"], step_id=run["agent_step"],
                  attempt=1, start_sha256=run["start_sha256"], after=_hashes(final, "final"), outcome="completed")


def _final_task(task_raw, task_pin):
    require(type(task_raw) is bytes and 0 < len(task_raw) <= 4 * 1024 * 1024 and _is_sha(task_pin)
            and sha(task_raw) == task_pin, "final task bytes differ from their pin")
    try:
        task = strict_json(task_raw)  # duplicate keys, NaN and non-UTF-8 refused, as in the receipt review
    except (ValueError, UnicodeDecodeError):
        raise PipelineError("final task bytes are not strict JSON") from None
    require(isinstance(task, dict), "final task receipt must be an object")
    return task


def _history_binding(run_sha256, task_pin, history_report):
    return {"schema": HISTORY_SCHEMA, "run_sha256": run_sha256, "task_sha256": task_pin,
            "report_sha256": pack_digest(history_report)}


def review_history(record, record_sha256, run, run_sha256, *, task_raw, task_pin, verifier_bytes,
                   transition_dir, attempt_dir, finish_sha256, context_bytes, final):
    """#97 finished-task review of the exact final task receipt bytes (task_raw, pinned by the reviewer).

    Returns the report, its pin and history_sha256: the pin of {run, final task bytes, report}, which
    settle_projected requires, so settlement reviews the same receipt that passed this review."""
    task = _final_task(task_raw, task_pin)
    _check_run(record, record_sha256, run, run_sha256, task.get("id"))
    require(_is_sha(finish_sha256), "finish receipt pin required")
    report = review_inspected_task(
        task, _receipt_dir(run, "transition_dir", transition_dir), _receipt_dir(run, "attempt_dir", attempt_dir),
        expected_plan_sha256=run["plan_sha256"],
        initial_sha256=run["initial_sha256"], verifier_bytes=verifier_bytes, inspect_sha256=run["inspect_sha256"],
        context_bytes=context_bytes, current=_hashes(final, "final"), terminal=True,
        expected=[{"step_id": run["agent_step"], "attempt": 1, "start_sha256": run["start_sha256"],
                   "finish_sha256": finish_sha256}])
    return {"report": report, "report_sha256": pack_digest(report), "task_sha256": task_pin,
            "history_sha256": pack_digest(_history_binding(run_sha256, task_pin, report))}


def settle_projected(record, record_sha256, run, run_sha256, pack, draft, private_reference, *, baseline,
                     before_delivery, after_delivery, history_report, history_sha256, verifier_bytes,
                     context_bytes, runtime_candidate_sha256, task_raw, task_pin, task_id, python_executable,
                     delivery_artifacts, delivery_pins, settlement=None):
    """Require the receipt reviewed by review_history, project the full inventory to source bytes, then settle.

    history_sha256 is review_history's retained pin: task_raw must be the exact final task bytes that passed
    the history review (terminal metadata such as source or workspace included, not only the candidate
    files), and its static plan must still be the frozen one. before_delivery/after_delivery: full workspace
    {path: bytes} the reviewer captures after the runtime's deliver step, at the start and end of this
    delivery review (not before native delivery); they must be identical. The candidate is derived here,
    never supplied by the caller."""
    _check_run(record, record_sha256, run, run_sha256, task_id)
    require(run["agent_step"] == "implement", "projection supports the reviewed implement step only")
    task = _final_task(task_raw, task_pin)
    require(task.get("id") == task_id, "final task receipt belongs to another task")
    require(isinstance(history_report, dict) and _is_sha(history_sha256)
            and pack_digest(_history_binding(run_sha256, task_pin, history_report)) == history_sha256,
            "final task receipt or history report differs from the reviewed history")
    require(plan_digest(task, initial_sha256=run["initial_sha256"], verifier_bytes=verifier_bytes)
            == run["plan_sha256"], "final task static plan differs from the frozen plan")
    policy = record["policy"]
    projection = project(
        pack, baseline, before_delivery, after_delivery,
        pack_options=dict(expected_pack_sha256=record["pack_sha256"],
                          allowed_source_paths=list(policy["source_paths"]),
                          allowed_writable_paths=list(policy["writable_paths"]),
                          allowed_check_ids=list(policy["check_ids"]), private_reference=private_reference),
        history_report=history_report, expected_history_sha256=pack_digest(history_report),
        expected_task_id=task_id,
        expected_plan_sha256=run["plan_sha256"], expected_inspect_sha256=run["inspect_sha256"],
        context_bytes=context_bytes, expected_context_sha256=run["context_sha256"],
        expected_runtime_sha256=runtime_candidate_sha256)
    report = settle(record, record_sha256, pack, draft, private_reference, baseline=baseline,
                    candidate=projection["candidate"],
                    candidate_inventory_sha256=projection["candidate_inventory_sha256"],
                    runtime_candidate_sha256=runtime_candidate_sha256, task_raw=task_raw, task_pin=task_pin,
                    task_id=task_id, python_executable=python_executable, delivery_artifacts=delivery_artifacts,
                    delivery_pins=delivery_pins, settlement=settlement)
    return {**report, "status": "settled_with_history_review_required", "history_reviewed": True,
            "run_sha256": run_sha256, "history_sha256": history_sha256,
            "full_inventory_sha256": projection["full_inventory_sha256"],
            "unresolved": [u for u in report["unresolved"]
                           if u != "#97 pre-delivery history review and full-inventory scope projection"]
                          + ["history reviewed after the task finished, not at a pre-delivery pause"]}
