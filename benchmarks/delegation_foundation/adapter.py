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


def check_runtime_digest(candidate, *, read_runtime_snapshot,
                         verifier_result, pinned_evaluator):
    """Bridge prototype bytes to the existing runner verifier's digest.

    A trusted callback returns (complete observed workspace mapping, runtime
    candidate digest) from the same quiescent root. Two matching observations
    are a consistency screen, not a race-proof snapshot or isolation.
    """
    from contract import is_digest
    prototype_digest = snapshot(candidate)
    if not callable(read_runtime_snapshot):
        raise Refusal("runtime snapshot callback required")
    if not isinstance(verifier_result, dict) or not is_digest(pinned_evaluator):
        raise Refusal("invalid verifier binding")
    pins = []
    for _ in range(2):
        try:
            observed, runtime_pin = read_runtime_snapshot()
        except (OSError, ValueError, TypeError) as exc:
            raise Refusal("runtime candidate snapshot unavailable") from exc
        if snapshot(observed) != prototype_digest or candidate != observed:
            raise Refusal("workspace differs from assembled candidate")
        if not is_digest(runtime_pin):
            raise Refusal("runtime candidate digest invalid")
        pins.append(runtime_pin)
    if pins[0] != pins[1]:
        raise Refusal("runtime digest unstable")
    if (verifier_result.get("sha256") != pinned_evaluator
            or verifier_result.get("candidate_sha256") != pins[0]
            or verifier_result.get("all_passed") is not True):
        raise Refusal("runtime verifier verdict failed or mismatched")
    return {"status": "review_required", "prototype_sha256": prototype_digest,
            "runtime_candidate_sha256": pins[0], "evaluator_sha256": pinned_evaluator}
