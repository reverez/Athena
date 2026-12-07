"""Read-only step-scope postcondition for trusted workspace inventories.

A passing audit is NOT filesystem confinement: it detects net changes in supplied
snapshots only. Callers own capture, quiescence, custody, permissions and rollback.
"""
from dataclasses import dataclass
import hashlib
import json
import re

PART = re.compile(r"[A-Za-z0-9_.-]{1,120}")
SHA = re.compile(r"[a-f0-9]{64}")
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
            *(f"lpt{i}" for i in range(1, 10))}
PROTECTED = {".git", ".hermeslab", "__pycache__"}


class ScopeError(ValueError):
    pass


def path_parts(path):
    """Conservative portable exact-file policy; not a general NTFS name validator."""
    if not isinstance(path, str) or not 0 < len(path) <= 240:
        raise ScopeError("invalid relative path")
    parts = path.split("/")
    for part in parts:
        if (not PART.fullmatch(part) or part in (".", "..") or part.endswith(".")
                or part.lower().split(".")[0] in RESERVED):
            raise ScopeError("invalid or unsupported relative path")
    return parts


def inventory_paths(paths):
    """Reject Windows aliases, including inconsistent casing of directory prefixes."""
    files, prefixes = {}, {}
    for path in paths:
        parts = path_parts(path)
        key = path.lower()
        if key in files:
            raise ScopeError("duplicate or case-alias file path")
        files[key] = path
        for i in range(1, len(parts) + 1):
            prefix = "/".join(parts[:i])
            lower = prefix.lower()
            if lower in prefixes and prefixes[lower] != prefix:
                raise ScopeError("case-alias directory or file path")
            prefixes[lower] = prefix
    for key in files:
        parts = key.split("/")
        if any("/".join(parts[:i]) in files for i in range(1, len(parts))):
            raise ScopeError("file/directory collision")
    return files


def manifest_digest(inventory):
    """Digest the complete declared relative-path/content-SHA256 inventory."""
    if not isinstance(inventory, dict):
        raise ScopeError("inventory must be a path-to-digest mapping")
    inventory_paths(inventory)
    for value in inventory.values():
        if not isinstance(value, str) or not SHA.fullmatch(value):
            raise ScopeError("invalid content digest")
    return hashlib.sha256(json.dumps(sorted(inventory.items()), ensure_ascii=True,
                                     separators=(",", ":")).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Scope:
    files: tuple
    baseline_sha256: str

    @classmethod
    def freeze(cls, allowed_files, before):
        """Require a separately reviewed explicit nonempty scope before a step runs."""
        if not isinstance(allowed_files, (list, tuple)) or not allowed_files:
            raise ScopeError("explicit nonempty allowed_files required")
        inventory_paths(allowed_files)
        for p in allowed_files:
            if any(part.lower() in PROTECTED for part in path_parts(p)):
                raise ScopeError("protected metadata may not be in scope")
        baseline = manifest_digest(before)
        # The union check refuses aliases and directory/file conversions rather
        # than guessing how the underlying filesystem will interpret them.
        inventory_paths(set(before) | set(allowed_files))
        return cls(tuple(sorted(allowed_files)), baseline)


def audit(scope, before, after):
    """Return a deterministic, digest-bound report of net file changes.

    Any invalid or stale scope/inventory raises ScopeError. Out-of-scope changes
    are reported with status 'scope_violation'; no state is mutated or applied.
    """
    if not isinstance(scope, Scope):
        raise ScopeError("frozen scope required")
    frozen = Scope.freeze(scope.files, before)
    if frozen != scope:
        raise ScopeError("scope or baseline changed")
    after_digest = manifest_digest(after)
    inventory_paths(set(before) | set(after) | set(scope.files))
    changes = []
    for path in sorted(set(before) | set(after)):
        old, new = before.get(path), after.get(path)
        if old == new:
            continue
        kind = "added" if old is None else "deleted" if new is None else "modified"
        changes.append({"path": path, "kind": kind, "before_sha256": old, "after_sha256": new,
                        "allowed": path in scope.files})
    violations = [row["path"] for row in changes if not row["allowed"]]
    return {
        "schema": "athena.factory-scope-audit/1",
        "status": "scope_violation" if violations else "net_changes_within_scope",
        "baseline_sha256": scope.baseline_sha256,
        "candidate_sha256": after_digest,
        "allowed_files": list(scope.files),
        "changes": changes,
        "violations": violations,
        "review_required": True,
    }
