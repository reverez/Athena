"""Review-only staging of a verified source export into a NEW disposable directory.

Requires a trusted, quiescent scratch parent and external approval of the source
manifest. This is not OS isolation, atomic task publication, or authorization.
"""
import json
import os
from pathlib import Path
import stat
import tempfile

from export import (ExportError, COMMIT, MAX_FILE_BYTES, MAX_TOTAL_BYTES,
                    approved_paths, blob_oid, require, sha256)

import sys
_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from factory.inventory import extra_streams  # noqa: E402
from factory.scope_audit import ScopeError  # noqa: E402


def no_streams(path):
    """Refuse named data streams: the inventory reads only the default stream, the native copy carries all."""
    try:
        found = extra_streams(path)
    except ScopeError as exc:
        raise ExportError(str(exc)) from None
    require(not found, "alternate data stream in staging tree")

REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True, allow_nan=False).encode("ascii"))


def check_object(path, directory):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode)
            and not (getattr(info, "st_file_attributes", 0) & REPARSE),
            "linked or reparse object refused")
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
            "unexpected filesystem object")
    if not directory:
        require(info.st_nlink == 1, "hard-linked file refused")
    return info


def validate_export(exported, *, expected_commit, expected_manifest, expected_receipt_sha256):
    require(isinstance(expected_commit, str) and COMMIT.fullmatch(expected_commit),
            "invalid pinned commit")
    require(isinstance(expected_manifest, dict), "invalid external source manifest")
    names = approved_paths(list(expected_manifest))
    require(isinstance(exported, dict) and isinstance(exported.get("files"), dict)
            and set(exported["files"]) == set(names)
            and exported.get("source_sha256") == expected_manifest,
            "source inventory differs from external manifest")
    receipt = exported.get("receipt")
    require(isinstance(receipt, dict) and set(receipt) == {
        "schema", "base_sha", "files", "total_bytes"}
        and receipt["schema"] == "athena.selfdev-git-source/1"
        and receipt["base_sha"] == expected_commit,
        "source receipt revision or schema mismatch")
    require(isinstance(expected_receipt_sha256, str)
            and digest(receipt) == expected_receipt_sha256
            and exported.get("receipt_sha256") == expected_receipt_sha256,
            "external receipt pin mismatch")
    rows = receipt["files"]
    require(isinstance(rows, list) and len(rows) == len(names), "receipt file count mismatch")
    verified = {}
    total = 0
    for name, row in zip(names, rows):
        raw = exported["files"][name]
        require(type(raw) is bytes and len(raw) <= MAX_FILE_BYTES, "invalid source bytes")
        total += len(raw)
        require(total <= MAX_TOTAL_BYTES, "source byte limit exceeded")
        require(isinstance(row, dict) and set(row) == {"path", "mode", "blob_oid", "bytes", "sha256"}
                and row["path"] == name and row["mode"] in ("100644", "100755")
                and type(row["bytes"]) is int and row["bytes"] == len(raw)
                and row["blob_oid"] == blob_oid(raw)
                and row["sha256"] == sha256(raw) == expected_manifest[name],
                "receipt or source byte mismatch")
        try:
            raw.decode("utf-8", errors="strict")
        except UnicodeError as exc:
            raise ExportError("source must be UTF-8 text") from exc
        require(b"\x00" not in raw, "binary source refused")
        verified[name] = raw
    require(type(receipt["total_bytes"]) is int and receipt["total_bytes"] == total,
            "receipt total mismatch")
    return verified


def inventory(root):
    """Read back a fresh, small, quiescent staging tree, rejecting unexpected objects."""
    check_object(root, True)
    no_streams(root)
    observed = {}
    directories = []
    total = 0
    pending = [root]
    entries = 0
    while pending:
        folder = pending.pop()
        for item in folder.iterdir():
            entries += 1
            require(entries <= 10000, "staging inventory entry limit exceeded")
            info = item.lstat()
            name = item.relative_to(root).as_posix()
            if stat.S_ISDIR(info.st_mode):
                check_object(item, True)
                no_streams(item)
                directories.append(name)
                pending.append(item)
            else:
                info = check_object(item, False)
                no_streams(item)
                require(info.st_size <= MAX_FILE_BYTES and total + info.st_size <= MAX_TOTAL_BYTES,
                        "staging inventory byte limit exceeded")
                with item.open("rb") as stream:
                    raw = stream.read(MAX_FILE_BYTES + 1)
                require(len(raw) == info.st_size, "staging file changed during readback")
                total += len(raw)
                observed[name] = sha256(raw)
    return observed, sorted(directories)


def stage(exported, scratch_parent, *, expected_commit, expected_manifest, expected_receipt_sha256):
    """Create a unique source-only directory, then compare exact inventory.

    Preflight is read-only. After creating a staging root, any error leaves that
    directory unapproved for operator inspection, never publishes a runnable task.
    The caller must keep the parent and stage quiescent; no hostile-race guarantee.
    """
    files = validate_export(exported, expected_commit=expected_commit,
                            expected_manifest=expected_manifest,
                            expected_receipt_sha256=expected_receipt_sha256)
    parent = Path(scratch_parent)
    require(parent.is_absolute() and ".." not in parent.parts, "absolute scratch parent required")
    for ancestor in [parent, *parent.parents]:
        check_object(ancestor, True)
    root = Path(tempfile.mkdtemp(prefix="athena-source-", dir=parent))
    check_object(root, True)
    expected_dirs = set()
    for name, raw in files.items():
        path = root
        parts = name.split("/")
        for part in parts[:-1]:
            path = path / part
            path.mkdir(exist_ok=True)
            check_object(path, True)
            expected_dirs.add(path.relative_to(root).as_posix())
        target = path / parts[-1]
        with target.open("xb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
    observed, dirs = inventory(root)
    require(observed == expected_manifest and dirs == sorted(expected_dirs),
            "staging inventory does not match approved source")
    return {"status": "staged_review_required", "submission_authorized": False,
            "source_root": str(root), "source_sha256": observed,
            "source_receipt_sha256": expected_receipt_sha256,
            "base_sha": expected_commit, "file_count": len(observed)}
