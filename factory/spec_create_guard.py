"""Proposed strict pre-publication checks for reviewed Factory task creation.

Read-only. The Lead must call these inside the actual create transaction,
under a trusted coordinator, before making a queued task visible.
"""
from .spec_submission import check_submission
from hermeslab import tasks, workflows


def preflight(*, source_capture, **submission):
    """Require a full-copy-compatible reviewed source, not a filtered digest."""
    binding = check_submission(capture=source_capture, **submission)
    # copy_source excludes these directory names. Apply a deliberately stricter
    # case-insensitive check to avoid Windows spelling/alias ambiguity.
    skipped = {name.casefold() for name in tasks.SKIP_DIRS}
    for relative in source_capture["inventory"]:
        dirs = relative.split("/")[:-1]
        if any(part.casefold() in skipped or part.casefold().startswith(".hermeslab")
               for part in dirs):
            raise ValueError("reviewed source contains an excluded directory")
    if source_capture["bytes"] > tasks.MAX_COPY_BYTES:
        raise ValueError("reviewed source exceeds runtime copy budget")
    # Per-file limits and path grammar remain the trusted capture provider's
    # responsibility. Exact copied inventories are checked again below.
    return binding


def check_prepared(*, source_capture, workspace_capture, baseline_capture,
                   prepared_task, pinned_verifier_bytes, **submission):
    """Check a prepared (not published) task and both actual copy inventories.

    This is not a transaction or authorization. The caller must independently
    establish approved source/root identities, verifier custody, complete
    quiescent captures and keep the draft unpublished until every check passes.
    """
    binding = preflight(source_capture=source_capture, **submission)
    for capture in (workspace_capture, baseline_capture):
        check_submission(capture=capture, **submission)
        if capture["inventory"] != source_capture["inventory"]:
            raise ValueError("prepared copy differs from reviewed source")
    if type(pinned_verifier_bytes) is not bytes or pinned_verifier_bytes != submission["verifier_bytes"]:
        raise ValueError("prepared verifier differs from reviewed bytes")
    draft = binding["draft"]
    if type(prepared_task) is not dict:
        raise ValueError("prepared task must be an object")
    for key in ("objective", "workflow", "mode", "acceptance", "criteria"):
        if prepared_task.get(key) != draft[key]:
            raise ValueError("prepared task differs from reviewed draft")
    expected_permissions = {"workspace_only": True, "apply_to_source": False,
                            "network": False, "max_agent_turns": 14,
                            "max_attempts": 2, **draft["permissions"]}
    if prepared_task.get("permissions") != expected_permissions:
        raise ValueError("prepared permissions differ")
    # Python equality treats True == 1; preserve exact JSON types when
    # comparing the full effective draft and runtime step payload.
    from .spec_submission import _canonical
    if _canonical(prepared_task["permissions"]) != _canonical(expected_permissions):
        raise ValueError("prepared permission types differ")
    expected_steps = workflows.with_independent_check(draft["steps"])
    if _canonical(prepared_task.get("steps")) != _canonical(expected_steps):
        raise ValueError("prepared steps or independent verifier gate differ")
    if prepared_task.get("independent_check") != {
            "sha256": submission["expected"]["verifier_sha256"]}:
        raise ValueError("prepared verifier pin differs")
    if (prepared_task.get("status") != "queued" or "runner" not in prepared_task
            or prepared_task["runner"] is not None or prepared_task.get("approved_gates")):
        raise ValueError("prepared task already active or preapproved")
    copy = prepared_task.get("source_copy")
    if (type(copy) is not dict or copy.get("skipped_large") != []
            or type(copy.get("bytes")) is not int or copy["bytes"] != source_capture["bytes"]):
        raise ValueError("runtime copy reports omissions or inconsistent byte count")
    return {**binding, "prepared_consistency": "matched",
            "publication_authorized": False}
