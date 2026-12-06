"""Offline observed-delta and runtime-digest bridge for trusted fixture snapshots."""
from contract import Refusal, Result, Subtask, integrate, snapshot


def derive_result(baseline, observed, task, *, outcome, elapsed_ms):
    """Derive delta from complete observed source mappings, not child declarations.

    Both mappings come from a trusted caller. They use the prototype's narrow
    portable path grammar; full repository trees containing protected paths
    need a separate immutable-file inventory before this can be generalized.
    No filesystem reads/writes, scheduling or runtime authorization here.
    """
    if not isinstance(task, Subtask):
        raise Refusal("invalid subtask")
    if snapshot(baseline) != task.base_sha256:
        raise Refusal("baseline drift")
    snapshot(observed)
    changes = {
        p: observed.get(p)
        for p in sorted(set(baseline) | set(observed))
        if baseline.get(p) != observed.get(p)
    }
    result = Result(task.id, task.parent, task.base_sha256, outcome, elapsed_ms, changes)
    # Use the existing contract rather than repeat its scope and budget rules.
    candidate, _ = integrate(task.parent, baseline, [task], [result],
                             budget_ms=task.budget_ms)
    if candidate != observed:
        raise Refusal("derived candidate differs from observed bytes")
    return result


def assemble(parent, baseline, tasks, observations, *, budget_ms):
    """Assemble observed child outputs under the existing serial merge rules.

    Observations must be ordered (task_id, full observed snapshot, outcome,
    elapsed_ms) tuples. A caller must independently establish completeness,
    child isolation and serial execution; this helper checks declarations.
    """
    if not isinstance(tasks, (list, tuple)) or not isinstance(observations, (list, tuple)):
        raise Refusal("invalid task/observation sequence")
    if len(tasks) != len(observations):
        raise Refusal("missing or extra observation")
    results = []
    for task, row in zip(tasks, observations):
        if not isinstance(task, Subtask) or not isinstance(row, tuple) or len(row) != 4:
            raise Refusal("invalid observation")
        task_id, observed, outcome, elapsed = row
        if task_id != task.id:
            raise Refusal("out-of-order observation")
        results.append(derive_result(baseline, observed, task,
                                     outcome=outcome, elapsed_ms=elapsed))
    return integrate(parent, baseline, tasks, results, budget_ms=budget_ms)


def check_runtime_digest(candidate, observed, *, read_runtime_digest,
                         verifier_result, pinned_evaluator):
    """Bridge prototype bytes to the existing runner verifier's digest.

    The trusted caller supplies complete independently observed workspace
    bytes, a zero-argument callback wrapping tasks.candidate_digest, and the
    runner's independent-check result. The callback is read-only by contract;
    no untrusted code or arbitrary command is accepted. Caller must ensure
    workspace is quiescent and match its independently observed inventory to
    the same root. This is not isolation or a race-proof filesystem snapshot.
    """
    from contract import is_digest
    prototype_digest = snapshot(candidate)
    if snapshot(observed) != prototype_digest or candidate != observed:
        raise Refusal("workspace differs from assembled candidate")
    if not callable(read_runtime_digest):
        raise Refusal("runtime digest callback required")
    if not isinstance(verifier_result, dict) or not is_digest(pinned_evaluator):
        raise Refusal("invalid verifier binding")
    try:
        before = read_runtime_digest()
        after = read_runtime_digest()
    except (OSError, ValueError) as exc:
        raise Refusal("runtime candidate digest unavailable") from exc
    if not is_digest(before) or before != after:
        raise Refusal("runtime digest invalid or unstable")
    if (verifier_result.get("sha256") != pinned_evaluator
            or verifier_result.get("candidate_sha256") != before
            or verifier_result.get("all_passed") is not True):
        raise Refusal("runtime verifier verdict failed or mismatched")
    return {"status": "review_required", "prototype_sha256": prototype_digest,
            "runtime_candidate_sha256": before, "evaluator_sha256": pinned_evaluator}
