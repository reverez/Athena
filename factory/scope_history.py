"""Read-only recovery review over externally pinned scope attempt history.

A clean review is not permission to resume, retry or deliver. The caller must
own the task lock, dedicated receipt directory, external pins and workspace.
"""
import os
from pathlib import Path
import stat

from .scope_audit import ScopeError, manifest_digest
from .scope_receipts import SHA, identity, paths, read_pinned, load_start, review, require

MAX_ATTEMPTS = 1000
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def plain(st):
    return not (stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & REPARSE)


def observed_names(directory, max_entries):
    """Refuse foreign entries, links and partial receipt directory captures."""
    st = directory.lstat()
    require(plain(st) and stat.S_ISDIR(st.st_mode), "unsupported receipt directory")
    names = set()
    with os.scandir(directory) as entries:
        for entry in entries:
            # Windows DirEntry.stat may report st_nlink=0 even for regular files.
            # Direct lstat obtains the file identity without following reparse points.
            s = (directory / entry.name).lstat()
            require(plain(s) and stat.S_ISREG(s.st_mode) and s.st_nlink == 1,
                    "unsupported receipt object")
            names.add(entry.name)
            require(len(names) <= max_entries, "unexpected receipt directory entries")
    return names


def check_history(directory, *, task_id, expected, initial_sha256, current):
    """Review an ordered history against trusted coordinator state.

    Expected rows have step_id, attempt, start_sha256 and finish_sha256.
    The initial digest is independently retained from the reviewed baseline.
    Directory must be dedicated to this task, not a shared step output folder.
    All historical records must have completed successfully within scope;
    failed/cancelled/interrupted attempts and discontinuities need operator review.
    """
    require(isinstance(initial_sha256, str) and SHA.fullmatch(initial_sha256),
            "initial inventory digest required")
    require(isinstance(expected, (list, tuple)) and len(expected) <= MAX_ATTEMPTS,
            "invalid expected history")
    identity(task_id, "validation", 1)
    directory = Path(directory)
    planned, names, counts = [], set(), {}
    seen_steps = set()
    last_step = None
    for row in expected:
        require(isinstance(row, dict) and set(row) == {
            "step_id", "attempt", "start_sha256", "finish_sha256"}, "invalid history row")
        key = identity(task_id, row["step_id"], row["attempt"])
        step = key["step_id"]
        require(step == last_step or step not in seen_steps, "noncontiguous step history")
        require(key["attempt"] == counts.get(step, 0) + 1, "attempt sequence gap")
        counts[step] = key["attempt"]
        seen_steps.add(step)
        last_step = step
        for field in ("start_sha256", "finish_sha256"):
            require(isinstance(row[field], str) and SHA.fullmatch(row[field]),
                    "missing external receipt pin; unfinished attempt")
        start, end = paths(directory, key)
        names.update((start.name, end.name))
        planned.append((key, start, end, row["start_sha256"], row["finish_sha256"]))
    try:
        require(observed_names(directory, 2 * MAX_ATTEMPTS) == names,
                "missing or unexpected attempt receipts")
        previous = initial_sha256
        for key, start, end, start_pin, end_pin in planned:
            scope, _ = load_start(start, key, start_pin)
            require(scope.baseline_sha256 == previous, "attempt baseline discontinuity")
            settled = read_pinned(end, end_pin)
            require("after" in settled, "missing settled inventory")
            result = review(directory, **key, start_sha256=start_pin, finish_sha256=end_pin,
                            current=settled["after"])
            require(result["status"] == "eligible_for_independent_verification",
                    "historical attempt requires operator review")
            previous = result["candidate_sha256"]
        require(manifest_digest(current) == previous, "current inventory differs from history")
        require(observed_names(directory, 2 * MAX_ATTEMPTS) == names,
                "receipt directory changed during review")
    except OSError as exc:
        raise ScopeError("receipt history could not be inspected") from exc
    return {"status": "history_consistent_review_required", "task_id": task_id,
            "attempts": len(planned), "candidate_sha256": previous,
            "resume_authorized": False, "retry_authorized": False,
            "delivery_authorized": False}
