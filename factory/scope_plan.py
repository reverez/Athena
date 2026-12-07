"""Bind the reviewed prepared task plan to subsequent scope recovery checks.

The pin must be retained by the trusted coordinator after independent prepared
task review, before publication. This module cannot confer execution authority.
"""
from .scope_receipts import SHA, digest, encode, require, identity
from .scope_task import review_task
from .scope_audit import ScopeError

TASK_STATIC = frozenset(("schema", "id", "created", "objective", "workflow", "mode",
                         "source", "workspace", "source_copy", "acceptance", "criteria",
                         "permissions", "independent_check"))
TASK_DYNAMIC = frozenset(("updated", "status", "runner", "result", "error",
                          "approved_gates", "awaiting_gate", "session_cleanup"))
STEP_STATIC = frozenset(("id", "title", "kind", "depends_on", "max_attempts",
                         "instructions", "from_decompose", "allowed_files", "speckit",
                         "fixes", "independent_check", "retrieve"))
# project: Factory Spec Kit decomposition. feature: the reviewed self-development draft (#110), whose single
# implementation step is from_decompose with exact allowed_files, so the same supervised gate applies.
WORKFLOWS = ("project", "feature")
STEP_REQUIRED = frozenset(("id", "title", "kind", "depends_on", "max_attempts"))
STEP_DYNAMIC = frozenset(("status", "attempts", "model", "route_reason", "started",
                          "finished", "result", "notes"))


def projection(task, initial_sha256, verifier_bytes):
    require(type(task) is dict and TASK_STATIC <= task.keys()
            and set(task) <= TASK_STATIC | TASK_DYNAMIC | {"steps"},
            "missing or unsupported task fields")
    require(type(task["schema"]) is int and task["schema"] == 1
            and task["mode"] == "supervised" and task["workflow"] in WORKFLOWS,
            "unsupported task profile")
    identity(task["id"], "validation", 1)
    require(isinstance(initial_sha256, str) and SHA.fullmatch(initial_sha256),
            "approved initial inventory digest required")
    require(type(verifier_bytes) is bytes and bool(verifier_bytes)
            and task["independent_check"] == {"sha256": digest(verifier_bytes)},
            "independent verifier bytes differ from task pin")
    perms = task["permissions"]
    require(type(perms) is dict and perms.get("workspace_only") is True
            and perms.get("network") is False and perms.get("apply_to_source") is False,
            "unsupported permissions")
    steps = task.get("steps")
    require(type(steps) is list and bool(steps), "missing task steps")
    projected = []
    for step in steps:
        require(type(step) is dict and STEP_REQUIRED <= step.keys()
                and set(step) <= STEP_STATIC | STEP_DYNAMIC, "unsupported step fields")
        projected.append({k: v for k, v in step.items() if k in STEP_STATIC})
    checks = [s for s in projected if s.get("independent_check") is True]
    require(len(checks) == 1 and checks[0]["kind"] == "verify"
            and projected[-1]["kind"] == "deliver"
            and projected[-1]["depends_on"] == [checks[0]["id"]],
            "reviewed verifier delivery gate required")
    return {"schema": "athena.factory-scope-plan/1",
            "initial_sha256": initial_sha256,
            "task": {k: task[k] for k in TASK_STATIC}, "steps": projected}


def plan_digest(task, *, initial_sha256, verifier_bytes):
    """Compute canonical static-plan identity; does not validate an approval."""
    try:
        return digest(encode(projection(task, initial_sha256, verifier_bytes)))
    except (TypeError, ValueError) as exc:
        if isinstance(exc, ScopeError):
            raise
        raise ScopeError("task plan is not canonical JSON") from exc


def freeze_plan(task, *, initial_sha256, verifier_bytes):
    """Pin only a pristine, independently reviewed prepared task."""
    pin = plan_digest(task, initial_sha256=initial_sha256, verifier_bytes=verifier_bytes)
    require(task.get("status") == "queued" and "runner" in task and task["runner"] is None
            and not task.get("approved_gates") and not task.get("awaiting_gate"),
            "prepared task already active or preapproved")
    for step in task["steps"]:
        require(step.get("status") == "pending" and type(step.get("attempts")) is int
                and step["attempts"] == 0
                and all(step.get(k) is None for k in ("model", "route_reason", "started", "finished", "result"))
                and not step.get("notes"), "prepared step is not pristine")
    return pin


def review_pinned_task(task, directory, *, expected_plan_sha256, initial_sha256,
                       verifier_bytes, expected, current):
    """Require the full reviewed static plan before historical scope review."""
    require(isinstance(expected_plan_sha256, str) and SHA.fullmatch(expected_plan_sha256),
            "independent plan pin required")
    actual = plan_digest(task, initial_sha256=initial_sha256, verifier_bytes=verifier_bytes)
    require(actual == expected_plan_sha256, "reviewed static task plan differs")
    scopes = [{"id": s["id"], "allowed_files": s.get("allowed_files")}
              for s in task["steps"] if s["kind"] == "agent"]
    result = review_task(task, directory, approved_task_id=task["id"], approved_steps=scopes,
                         expected=expected, initial_sha256=initial_sha256, current=current)
    return {**result, "plan_sha256": actual, "plan_status": "static_plan_matched",
            "execution_authorized": False}
