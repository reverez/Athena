"""Read-only immutable reviewed-plan guard for strict supervised recovery."""
import hashlib
import re

from hermeslab import workflows
from .spec_submission import _canonical

TASK_ID = re.compile(r"t-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}")
SHA = re.compile(r"[a-f0-9]{64}")
MUTABLE_STEP = {"status", "attempts", "model", "route_reason", "started",
                "finished", "result"}


def _digest(obj):
    return hashlib.sha256(_canonical(obj)).hexdigest()


def _pin(value):
    if type(value) is not str or not SHA.fullmatch(value):
        raise ValueError("invalid independently retained digest")


def _same(actual, expected, message):
    if _canonical(actual) != _canonical(expected):
        raise ValueError(message)


def check_plan(*, task, reviewed_draft, expected, verifier_bytes):
    """Compare immutable task contract against independently retained pins.

    This complements scope history, not a resume decision. External custody
    of draft, roots, verifier bytes and approval is required. Caller must hold
    the task lock, settle prior processes, and validate mutable history.
    """
    if type(expected) is not dict or set(expected) != {
            "draft_sha256", "verifier_sha256", "task_id", "source", "workspace"}:
        raise ValueError("invalid reviewed plan pins")
    for name in ("draft_sha256", "verifier_sha256"):
        _pin(expected[name])
    if type(expected["task_id"]) is not str or not TASK_ID.fullmatch(expected["task_id"]):
        raise ValueError("invalid expected task identity")
    for name in ("source", "workspace"):
        if type(expected[name]) is not str or not expected[name]:
            raise ValueError("missing reviewed root identity")
    if type(reviewed_draft) is not dict or _digest(reviewed_draft) != expected["draft_sha256"]:
        raise ValueError("reviewed draft digest mismatch")
    if reviewed_draft.get("mode") != "supervised":
        raise ValueError("strict supervised draft required")
    if type(task) is not dict or task.get("schema") != 1 or type(task.get("schema")) is not int:
        raise ValueError("unsupported task state")
    for key in ("source", "workspace"):
        _same(task.get(key), expected[key], "task root identity changed")
    _same(task.get("id"), expected["task_id"], "task identity changed")
    for key in ("objective", "workflow", "mode", "acceptance", "criteria"):
        _same(task.get(key), reviewed_draft[key], "reviewed task contract changed")
    permissions = {"workspace_only": True, "apply_to_source": False,
                   "network": False, "max_agent_turns": 14,
                   "max_attempts": 2, **reviewed_draft["permissions"]}
    if (permissions["workspace_only"] is not True
            or permissions["network"] is not False
            or permissions["apply_to_source"] is not False):
        raise ValueError("unsafe reviewed permissions")
    _same(task.get("permissions"), permissions, "reviewed permissions changed")
    if (type(verifier_bytes) is not bytes or not 0 < len(verifier_bytes) <= 1048576
            or hashlib.sha256(verifier_bytes).hexdigest() != expected["verifier_sha256"]):
        raise ValueError("reviewed verifier bytes changed")
    _same(task.get("independent_check"), {"sha256": expected["verifier_sha256"]},
          "reviewed verifier identity changed")
    steps = task.get("steps")
    planned = workflows.with_independent_check(reviewed_draft["steps"])
    if type(steps) is not list or len(steps) != len(planned):
        raise ValueError("reviewed step membership changed")
    for actual, original in zip(steps, planned):
        if type(actual) is not dict or set(actual) != set(original):
            # Reject dynamic feedback/model_override and unknown fields.
            # Strict initial profile needs explicit review for retries.
            raise ValueError("reviewed step fields changed")
        _same({k: v for k, v in actual.items() if k not in MUTABLE_STEP},
              {k: v for k, v in original.items() if k not in MUTABLE_STEP},
              "reviewed step contract changed")
    return {"status": "review_required", "task_id": expected["task_id"],
            "draft_sha256": expected["draft_sha256"],
            "verifier_sha256": expected["verifier_sha256"],
            "immutable_plan_matches": True, "resume_authorized": False,
            "limitations": "Static task contract only; scope history, actual root and receipt custody, process settlement, approval and runtime state remain external."}
