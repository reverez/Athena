"""Deterministic hashes for files, directory trees and JSON values."""
import hashlib
import json
from pathlib import Path

IGNORED_DIRS = {"__pycache__", ".git", ".pytest_cache"}


def canonical(obj):
    """Canonical JSON bytes: sorted keys, no whitespace, UTF-8. Hash input for every JSON digest."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def json_hash(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_files(root):
    """{relative posix path: sha256} for every regular file under root, skipping caches."""
    root = Path(root)
    out = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part in IGNORED_DIRS for part in rel.parts) or not p.is_file():
            continue
        out[rel.as_posix()] = file_hash(p)
    return out


def tree_hash(root):
    """sha256 of the sorted (path, content hash) list: identical trees hash identically on any machine."""
    return json_hash(sorted(tree_files(root).items()))
