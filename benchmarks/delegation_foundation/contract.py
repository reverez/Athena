"""Pure, offline delegation merge contract; not a dispatcher or filesystem sandbox."""
from dataclasses import dataclass
import hashlib
import json
import re

ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
PART = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,79}")
SHA = re.compile(r"[0-9a-f]{64}")
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
            *(f"lpt{i}" for i in range(1, 10))}
PROTECTED = {".git", ".hermeslab", "__pycache__", "tests", "verifier", "state"}


class Refusal(ValueError):
    pass


def path_key(path):
    # Intentionally narrow, portable fixture policy, not a general Windows path validator.
    if not isinstance(path, str) or len(path) > 240:
        raise Refusal("invalid path")
    parts = path.split("/")
    for p in parts:
        if (not PART.fullmatch(p) or p.endswith(".")
                or p.lower().split(".")[0] in RESERVED or p.lower() in PROTECTED
                or p.lower() in {"test", "checks.py", "conftest.py"} or p.lower().startswith("test_")):
            raise Refusal("invalid or protected path: " + path)
    return path.lower()


def keyset(paths):
    keys = {}
    for p in paths:
        k = path_key(p)
        if k in keys:
            raise Refusal("case-insensitive path collision")
        keys[k] = p
    for k in keys:
        if any("/".join(k.split("/")[:i]) in keys for i in range(1, len(k.split("/")))):
            raise Refusal("file/directory collision")
    return keys


def snapshot(files):
    if not isinstance(files, dict):
        raise Refusal("snapshot must be a mapping")
    keyset(files)
    if any(type(v) is not bytes for v in files.values()):
        raise Refusal("snapshot values must be bytes")
    return hashlib.sha256(json.dumps(
        sorted((p, hashlib.sha256(v).hexdigest()) for p, v in files.items()),
        ensure_ascii=True, separators=(",", ":")).encode("ascii")).hexdigest()


def valid_id(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def is_digest(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


@dataclass(frozen=True)
class Subtask:
    id: str
    parent: str
    base_sha256: str
    writable: tuple
    budget_ms: int


@dataclass(frozen=True)
class Result:
    id: str
    parent: str
    base_sha256: str
    outcome: str
    elapsed_ms: int
    changes: dict


@dataclass(frozen=True)
class Verdict:
    candidate_sha256: str
    evaluator_sha256: str
    receipt_sha256: str
    all_passed: bool


def integrate(parent, baseline, tasks, results, *, budget_ms):
    """Merge disjoint child deltas over one immutable base, entirely in memory.

    The parent receives results in declared serial order. This function cannot establish
    actual scheduling, child isolation, elapsed-time authenticity or evaluator independence.
    A refusal returns no candidate and does not mutate any caller-owned mapping.
    """
    if not valid_id(parent) or type(budget_ms) is not int or budget_ms <= 0:
        raise Refusal("invalid parent or budget")
    base = snapshot(baseline)
    if not isinstance(tasks, (list, tuple)) or not tasks or not isinstance(results, (list, tuple)):
        raise Refusal("invalid tasks/results")
    if len(tasks) != len(results):
        raise Refusal("missing or extra result")
    scope = {}
    seen = set()
    for task in tasks:
        if (not isinstance(task, Subtask) or not valid_id(task.id) or task.id in seen
                or task.parent != parent or task.base_sha256 != base
                or type(task.budget_ms) is not int or task.budget_ms <= 0
                or not isinstance(task.writable, tuple) or not task.writable):
            raise Refusal("invalid or stale subtask")
        seen.add(task.id)
        for key, exact in keyset(task.writable).items():
            if key in scope or any(key.startswith(k + "/") or k.startswith(key + "/") for k in scope):
                raise Refusal("overlapping child scope")
            scope[key] = exact
    candidate = dict(baseline)
    elapsed = 0
    original = keyset(baseline)
    for task, result in zip(tasks, results):
        if (not isinstance(result, Result) or result.id != task.id or result.parent != parent
                or result.base_sha256 != base):
            raise Refusal("stale, unexpected or out-of-order result")
        if result.outcome != "completed":
            raise Refusal("child not completed")
        if type(result.elapsed_ms) is not int or not 0 < result.elapsed_ms <= task.budget_ms:
            raise Refusal("child budget exceeded or invalid elapsed time")
        elapsed += result.elapsed_ms
        if elapsed > budget_ms:
            raise Refusal("parent budget exceeded")
        if not isinstance(result.changes, dict) or not result.changes:
            raise Refusal("missing child changes")
        keyset(result.changes)
        for p, value in result.changes.items():
            key = path_key(p)
            if p not in task.writable or (key in original and original[key] != p):
                raise Refusal("out-of-scope or alias edit")
            if value is None:
                if p not in baseline:
                    raise Refusal("cannot remove absent file")
                del candidate[p]
            elif type(value) is bytes:
                if baseline.get(p) == value:
                    raise Refusal("no-op edit")
                candidate[p] = value
            else:
                raise Refusal("change must be bytes or null")
    # Also catches clashes introduced across base and newly added paths.
    digest = snapshot(candidate)
    return candidate, digest


def review(candidate, verdict, *, pinned_evaluator):
    """Bind a declared independent verdict to exact bytes; no apply or acceptance authority."""
    digest = snapshot(candidate)
    if (not isinstance(verdict, Verdict) or not is_digest(pinned_evaluator)
            or verdict.candidate_sha256 != digest or verdict.evaluator_sha256 != pinned_evaluator
            or not is_digest(verdict.receipt_sha256) or verdict.all_passed is not True):
        raise Refusal("missing, failed or mismatched independent verdict")
    return {"candidate_sha256": digest, "status": "review_required",
            "evaluator_receipt_sha256": verdict.receipt_sha256}
