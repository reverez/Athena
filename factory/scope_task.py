"""Read-only mapping from strict supervised task state to scope receipt history.

The coordinator must hold the task lock, supply independently reviewed scope
and receipt pins, and establish process settlement. No state change or authority.
"""
from pathlib import Path

from .scope_audit import ScopeError, inventory_paths, path_parts, PROTECTED
from .scope_history import check_history, MAX_ATTEMPTS
from .scope_receipts import identity, paths, load_start, require


def checked_scope(files):
    require(isinstance(files, (list, tuple)) and bool(files), "explicit scope required")
    inventory_paths(files)
    require(not any(part.lower() in PROTECTED for p in files for part in path_parts(p)),
            "protected metadata may not be in scope")
    return tuple(sorted(files))


def review_task(task, directory, *, approved_task_id, approved_steps, expected,
                initial_sha256, current, terminal=False):
    """Reconcile actual task step counters/status with reviewed scoped attempts.

    Initial profile permits only supervised mapped agent steps, one successful
    attempt per completed step, and deterministic inspect/verify/deliver steps.
    Any failed, interrupted-in-progress, skipped or retrying scoped step requires
    operator review. No new task state is returned or written.

    terminal=True reviews a finished task instead of a recovery state: status done,
    no active runner and every step done. It never makes a finished task resumable;
    the caller must hold the settled final inventory under the task lock.
    """
    require(isinstance(task, dict) and task.get("id") == approved_task_id,
            "task identity differs from approval")
    identity(approved_task_id, "validation", 1)
    require(task.get("mode") == "supervised", "strict scope profile requires supervised mode")
    if terminal is True:
        require(task.get("status") == "done" and task.get("runner") is None
                and isinstance(task.get("steps"), list) and bool(task["steps"])
                and all(isinstance(s, dict) and s.get("status") == "done" for s in task["steps"]),
                "terminal review requires a finished task with every step done and no runner")
    else:
        require(terminal is False, "terminal must be a boolean")
        require(task.get("status") in ("queued", "awaiting-approval", "interrupted", "needs-review", "running"),
                "task state outside recovery profile")
    require(isinstance(approved_steps, (list, tuple)) and 0 < len(approved_steps) <= MAX_ATTEMPTS,
            "invalid approved steps")
    frozen = {}
    for row in approved_steps:
        require(isinstance(row, dict) and set(row) == {"id", "allowed_files"},
                "invalid approved step")
        sid = identity(approved_task_id, row["id"], 1)["step_id"]
        require(sid not in frozen, "duplicate approved step")
        frozen[sid] = checked_scope(row["allowed_files"])
    steps = task.get("steps")
    require(isinstance(steps, list) and bool(steps), "invalid task steps")
    seen, completed, observed, settled = set(), set(), [], []
    pending_agent = False
    for step in steps:
        require(isinstance(step, dict), "invalid task step")
        sid = identity(approved_task_id, step.get("id"), 1)["step_id"]
        require(sid not in seen, "duplicate task step")
        deps = step.get("depends_on")
        require(isinstance(deps, list) and all(isinstance(d, str) and d in seen for d in deps)
                and len(deps) == len(set(deps)), "invalid task dependencies")
        status = step.get("status")
        count = step.get("attempts")
        require(type(count) is int and count >= 0, "invalid attempt count")
        require(status in ("done", "pending"), "unsettled or failed step requires review")
        if status == "done":
            require(count > 0 and set(deps) <= completed, "completed step lacks settled dependencies")
            completed.add(sid)
        else:
            require(count == 0, "pending step has historical attempts")
        seen.add(sid)
        kind = step.get("kind")
        if kind == "agent":
            require(sid in frozen and step.get("from_decompose") is True
                    and not step.get("self_check"), "unreviewed or unsupported agent step")
            require(checked_scope(step.get("allowed_files")) == frozen[sid],
                    "task scope differs from approval")
            observed.append(sid)
            if status == "pending":
                pending_agent = True
            else:
                require(not pending_agent and count == 1, "noncontiguous or repeated agent attempt")
                settled.append((sid, count))
        else:
            require(kind in ("inspect", "verify", "deliver") and not step.get("self_check")
                    and not step.get("spec_check") and sid not in frozen,
                    "unsupported step in strict scope profile")
    require(observed == list(frozen), "approved step order or membership changed")
    if settled:
        gates = task.get("approved_gates", [])
        require(isinstance(gates, list) and "decomposition" in gates,
                "recorded decomposition gate missing")
    require(isinstance(expected, (list, tuple)) and len(expected) == len(settled),
            "receipt history differs from task attempt counts")
    for row, (sid, count) in zip(expected, settled):
        require(isinstance(row, dict) and row.get("step_id") == sid
                and type(row.get("attempt")) is int and row["attempt"] == count,
                "receipt history differs from task step order")
        key = identity(approved_task_id, sid, count)
        start, _ = paths(Path(directory), key)
        scope, _ = load_start(start, key, row.get("start_sha256"))
        require(scope.files == frozen[sid], "historical scope differs from approval")
    report = check_history(directory, task_id=approved_task_id, expected=expected,
                           initial_sha256=initial_sha256, current=current)
    return {**report, "settled_scoped_steps": [sid for sid, _ in settled],
            "pending_scoped_steps": [sid for sid in observed if sid not in completed],
            "task_state_authorized": False}
