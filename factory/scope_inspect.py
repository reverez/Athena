"""Review-only initial inspect transition for the strict Factory scope profile.

The native deterministic inspect step writes .hermeslab/context.md in the
workspace. Admit exactly that one addition before agent history begins, never
a generic rebaseline or protected-path agent permission.
"""
from pathlib import Path

from .scope_audit import manifest_digest, inventory_paths
from .scope_plan import plan_digest
from .scope_receipts import SHA, identity, digest, encode, read_pinned, write_once, require
from .scope_task import review_task

CONTEXT_PATH = ".hermeslab/context.md"
SCHEMA = "athena.factory-inspect-transition/1"
MAX_CONTEXT_BYTES = 5 * 2**20


def check_plan(task, expected_plan_sha256, initial_sha256, verifier_bytes):
    require(isinstance(expected_plan_sha256, str) and SHA.fullmatch(expected_plan_sha256),
            "independent plan pin required")
    require(plan_digest(task, initial_sha256=initial_sha256, verifier_bytes=verifier_bytes)
            == expected_plan_sha256, "reviewed static task plan differs")
    first = task["steps"][0]
    require(first["kind"] == "inspect" and first["id"] == "inspect"
            and first["depends_on"] == [] and first.get("status") == "done"
            and type(first.get("attempts")) is int and first["attempts"] == 1,
            "single completed initial inspect required")


def receipt_path(directory, task_id):
    key = identity(task_id, "inspect", 1)
    directory = Path(directory)
    require(directory.is_dir(), "approved transition receipt directory unavailable")
    return directory / (digest(encode(key)) + ".inspect.json")


def transition(task_id, plan_sha256, initial_sha256, before, after, context_bytes):
    require(manifest_digest(before) == initial_sha256, "original baseline differs from approval")
    require(CONTEXT_PATH not in before, "initial context file must be absent")
    require(type(context_bytes) is bytes and 0 < len(context_bytes) <= MAX_CONTEXT_BYTES,
            "invalid observed context bytes")
    context_sha256 = digest(context_bytes)
    required = {**before, CONTEXT_PATH: context_sha256}
    candidate = manifest_digest(after)
    require(after == required, "inspect changed more than the exact new context file")
    # Reject case/path collisions across both observations, not just within each.
    inventory_paths(set(before) | set(after))
    return {"schema": SCHEMA, **identity(task_id, "inspect", 1),
            "plan_sha256": plan_sha256, "initial_sha256": initial_sha256,
            "candidate_sha256": candidate, "context_sha256": context_sha256,
            "before": dict(before), "after": dict(after)}


def record_inspect(task, directory, *, expected_plan_sha256, initial_sha256,
                   verifier_bytes, before, after, context_bytes):
    """Persist the exact initial coordinator-owned transition, once.

    The trusted caller must have observed successful native inspect and retained
    its actual output bytes independently of any agent. Capture must precede
    all subsequent work. The returned pin is not an authorization.
    """
    check_plan(task, expected_plan_sha256, initial_sha256, verifier_bytes)
    require(all(s.get("status") == "pending" and type(s.get("attempts")) is int
                and s["attempts"] == 0 for s in task["steps"][1:]),
            "inspect transition must precede subsequent attempts")
    value = transition(task["id"], expected_plan_sha256, initial_sha256,
                       before, after, context_bytes)
    return write_once(receipt_path(directory, task["id"]), value)


def review_inspected_task(task, transition_directory, attempt_directory, *,
                          expected_plan_sha256, initial_sha256, verifier_bytes,
                          inspect_sha256, context_bytes, expected, current, terminal=False):
    """Review original plan, exact inspect transition and subsequent scope history.

    The inspect receipt lives outside the dedicated agent-attempt directory.
    Its pin and context bytes must be independently retained; never regenerate
    them from the current workspace to make recovery pass.
    """
    check_plan(task, expected_plan_sha256, initial_sha256, verifier_bytes)
    value = read_pinned(receipt_path(transition_directory, task["id"]), inspect_sha256)
    require(set(value) == {"schema", "task_id", "step_id", "attempt", "plan_sha256",
                           "initial_sha256", "candidate_sha256", "context_sha256", "before", "after"},
            "invalid inspect transition fields")
    recomputed = transition(task["id"], expected_plan_sha256, initial_sha256,
                            value["before"], value["after"], context_bytes)
    require(encode(value) == encode(recomputed), "inspect transition identity or evidence differs")
    scopes = [{"id": s["id"], "allowed_files": s.get("allowed_files")}
              for s in task["steps"] if s["kind"] == "agent"]
    result = review_task(task, attempt_directory, approved_task_id=task["id"],
                         approved_steps=scopes, expected=expected,
                         initial_sha256=recomputed["candidate_sha256"], current=current,
                         terminal=terminal)
    return {**result, "plan_sha256": expected_plan_sha256,
            "inspect_sha256": inspect_sha256,
            "inspect_status": "initial_transition_matched",
            "execution_authorized": False}
