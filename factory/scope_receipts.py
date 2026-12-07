"""Immutable scope-audit attempt receipts for a trusted coordinator.

No runner, dispatch, task-state transition or retry authority. The coordinator
must exclusively own the receipt directory, serialize attempts and retain the
returned pins independently. A partial write is evidence, not permission to retry.
"""
import hashlib
import json
import os
from pathlib import Path
import re

from .scope_audit import Scope, ScopeError, audit, manifest_digest

ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}")
SHA = re.compile(r"[a-f0-9]{64}")
START = "athena.scope-attempt-start/1"
FINISH = "athena.scope-attempt-finish/1"
MAX_RECEIPT_BYTES = 8 * 2**20
OUTCOMES = ("completed", "failed", "cancelled", "interrupted")


def require(condition, message):
    if not condition:
        raise ScopeError(message)


def identity(task_id, step_id, attempt):
    require(isinstance(task_id, str) and ID.fullmatch(task_id), "invalid task ID")
    require(isinstance(step_id, str) and ID.fullmatch(step_id), "invalid step ID")
    require(type(attempt) is int and 1 <= attempt <= 10000, "invalid attempt")
    return {"task_id": task_id, "step_id": step_id, "attempt": attempt}


def encode(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("ascii")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def paths(directory, key):
    directory = Path(directory)
    require(directory.is_dir(), "approved receipt directory unavailable")
    stem = digest(encode(key))
    return directory / (stem + ".start.json"), directory / (stem + ".finish.json")


def write_once(path, value):
    raw = encode(value)
    require(len(raw) <= MAX_RECEIPT_BYTES, "receipt size limit exceeded")
    # Exclusive create prevents overwrite. A failed/partial write remains
    # visible and must block retry, even if the caller never received its pin.
    try:
        with path.open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
    except OSError as exc:
        raise ScopeError("receipt write refused or incomplete; preserve evidence") from exc
    return digest(raw)


def unique(pairs):
    obj = {}
    for k, v in pairs:
        require(k not in obj, "duplicate receipt key")
        obj[k] = v
    return obj


def reject_constant(_):
    raise ScopeError("nonfinite receipt value")


def read_pinned(path, pin):
    require(isinstance(pin, str) and SHA.fullmatch(pin), "external receipt digest required")
    try:
        with path.open("rb") as f:
            raw = f.read(MAX_RECEIPT_BYTES + 1)
    except OSError as exc:
        raise ScopeError("required attempt receipt unavailable") from exc
    require(len(raw) <= MAX_RECEIPT_BYTES and digest(raw) == pin, "receipt bytes differ from pin")
    try:
        obj = json.loads(raw.decode("ascii"), object_pairs_hook=unique, parse_constant=reject_constant)
        require(isinstance(obj, dict) and encode(obj) == raw, "noncanonical receipt")
    except (ValueError, UnicodeError, TypeError) as exc:
        raise ScopeError("invalid receipt bytes") from exc
    return obj


def begin(directory, *, task_id, step_id, attempt, allowed_files, before):
    """Persist the reviewed pre-attempt scope before any agent execution."""
    key = identity(task_id, step_id, attempt)
    start, finish = paths(directory, key)
    require(not finish.exists(), "finish receipt already exists")
    scope = Scope.freeze(allowed_files, before)
    value = {"schema": START, **key, "allowed_files": list(scope.files),
             "baseline_sha256": scope.baseline_sha256, "before": dict(before)}
    return write_once(start, value)


def load_start(path, key, pin):
    value = read_pinned(path, pin)
    require(set(value) == {"schema", *key, "allowed_files", "baseline_sha256", "before"}
            and value["schema"] == START and all(value[k] == v for k, v in key.items()),
            "start receipt identity mismatch")
    scope = Scope.freeze(value["allowed_files"], value["before"])
    require(list(scope.files) == value["allowed_files"] and
            scope.baseline_sha256 == value["baseline_sha256"], "start scope or baseline mismatch")
    return scope, value["before"]


def finish_value(key, start_sha256, scope, before, after, outcome):
    require(isinstance(outcome, str) and outcome in OUTCOMES, "invalid attempt outcome")
    report = audit(scope, before, after)
    return {"schema": FINISH, **key, "start_sha256": start_sha256,
            "outcome": outcome, "after": dict(after), "audit": report}


def finish(directory, *, task_id, step_id, attempt, start_sha256, after, outcome):
    """Persist observed final inventory after independently confirmed settlement.

    Failed or cancelled attempts are still recorded; neither can become eligible
    for verification. If capture fails, do not fabricate a finish receipt.
    """
    key = identity(task_id, step_id, attempt)
    start, end = paths(directory, key)
    scope, before = load_start(start, key, start_sha256)
    return write_once(end, finish_value(key, start_sha256, scope, before, after, outcome))


def review(directory, *, task_id, step_id, attempt, start_sha256, finish_sha256, current):
    """Revalidate both externally retained pins and exact current inventory.

    Missing, partial, stale, altered or unpinned receipts raise ScopeError.
    An unfinished attempt must be sent to operator review, not rebaselined.
    """
    key = identity(task_id, step_id, attempt)
    start, end = paths(directory, key)
    scope, before = load_start(start, key, start_sha256)
    value = read_pinned(end, finish_sha256)
    require(set(value) == {"schema", *key, "start_sha256", "outcome", "after", "audit"},
            "finish receipt fields mismatch")
    expected = finish_value(key, start_sha256, scope, before, value["after"], value["outcome"])
    require(encode(value) == encode(expected), "finish receipt identity or audit mismatch")
    require(manifest_digest(current) == value["audit"]["candidate_sha256"],
            "current inventory differs from settled attempt")
    eligible = (value["outcome"] == "completed" and
                value["audit"]["status"] == "net_changes_within_scope")
    return {"status": "eligible_for_independent_verification" if eligible else "needs-review",
            **key, "start_sha256": start_sha256, "finish_sha256": finish_sha256,
            "candidate_sha256": value["audit"]["candidate_sha256"],
            "violations": value["audit"]["violations"], "outcome": value["outcome"],
            "retry_authorized": False, "delivery_authorized": False}
