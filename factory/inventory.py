"""Bounded, read-only inventory of a trusted, quiescent workspace.

This deliberately refuses unsupported filesystem objects instead of skipping them.
It is a net-change observation utility, not an adversarial filesystem sandbox.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat

from .scope_audit import ScopeError, inventory_paths, manifest_digest

REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


@dataclass(frozen=True)
class Limits:
    max_files: int = 10000
    max_file_bytes: int = 5 * 2**20
    max_total_bytes: int = 200 * 2**20
    max_entries: int = 20000

    def validate(self):
        for value in (self.max_files, self.max_file_bytes, self.max_total_bytes, self.max_entries):
            if type(value) is not int or value <= 0:
                raise ScopeError("capture limits must be positive integers")


def plain(st):
    return not (stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & REPARSE)


def identity(st):
    # Do not use atime, which can change solely because of our reads.
    return (st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_size,
            st.st_mtime_ns, st.st_ctime_ns, getattr(st, "st_file_attributes", 0))


def directory_identity(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_mtime_ns, st.st_ctime_ns,
            getattr(st, "st_file_attributes", 0))


def assert_dir(path):
    st = path.lstat()
    if not plain(st) or not stat.S_ISDIR(st.st_mode):
        raise ScopeError("workspace directory is a link, reparse point or non-directory")
    return st


def check_root(root):
    # Do not resolve() through junctions. Check each ancestor of the supplied
    # absolute path, including the root, before traversing.
    for parent in reversed((root, *root.parents)):
        assert_dir(parent)


def read_file(path, st, max_bytes):
    if not plain(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise ScopeError("unsupported file object or hard link")
    if st.st_size > max_bytes:
        raise ScopeError("inventory byte budget exceeded")
    h = hashlib.sha256()
    count = 0
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        before = os.fstat(fd)
        if not plain(before) or identity(before) != identity(st):
            raise ScopeError("file changed before capture")
        while True:
            block = os.read(fd, min(1 << 20, max_bytes - count + 1))
            if not block:
                break
            count += len(block)
            if count > max_bytes:
                raise ScopeError("inventory byte budget exceeded")
            h.update(block)
        if count != st.st_size or identity(os.fstat(fd)) != identity(st):
            raise ScopeError("file changed during capture")
    finally:
        os.close(fd)
    if identity(path.lstat()) != identity(st):
        raise ScopeError("file changed after capture")
    return h.hexdigest(), count


def capture_once(root, limits):
    check_root(root)
    files, metadata, directories, all_paths = {}, {}, {}, {}
    total = 0
    stack = [root]
    while stack:
        folder = stack.pop()
        initial = assert_dir(folder)
        rel_dir = folder.relative_to(root).as_posix()
        directories[rel_dir] = directory_identity(initial)
        with os.scandir(folder) as entries:
            for entry in entries:
                path = Path(entry.path)
                rel = path.relative_to(root).as_posix()
                # Validate directories too, including empty ones, and avoid
                # accumulating an unbounded scandir listing.
                from .scope_audit import path_parts
                path_parts(rel)
                key = rel.lower()
                if key in all_paths:
                    raise ScopeError("duplicate or case-alias filesystem path")
                all_paths[key] = rel
                if len(all_paths) > limits.max_entries:
                    raise ScopeError("inventory entry budget exceeded")
                st = path.lstat()
                if not plain(st):
                    raise ScopeError("link or reparse point in workspace")
                if stat.S_ISDIR(st.st_mode):
                    stack.append(path)
                else:
                    if len(files) >= limits.max_files:
                        raise ScopeError("inventory file-count budget exceeded")
                    digest, size = read_file(path, st, min(limits.max_file_bytes,
                                                          limits.max_total_bytes - total))
                    total += size
                    files[rel] = digest
                    metadata[rel] = identity(st)
        if directory_identity(assert_dir(folder)) != directories[rel_dir]:
            raise ScopeError("directory changed during capture")
    # Check previously traversed directories again; this also includes the root.
    for rel, expected in directories.items():
        if directory_identity(assert_dir(root / rel)) != expected:
            raise ScopeError("directory changed after capture")
    inventory_paths(files)
    return files, metadata, directories, total


def capture(root, *, limits=Limits()):
    """Two bounded passes, with identical file digests and metadata required.

    Only call after the coordinator establishes process quiescence, permissions
    and an approved root. No files, including metadata, are intentionally skipped.
    Empty directories are checked for stability within the capture but are not part
    of the file-content inventory. Alternate streams, ACLs and transient writes
    are not inventoried. No claim of atomic or hostile-writer-safe capture.
    """
    if not isinstance(limits, Limits):
        raise ScopeError("invalid capture limits")
    limits.validate()
    root = Path(os.path.abspath(root))
    try:
        first = capture_once(root, limits)
        second = capture_once(root, limits)
        if first != second:
            raise ScopeError("workspace changed between capture passes")
        check_root(root)
    except OSError as exc:
        raise ScopeError("workspace inventory could not be captured completely") from exc
    files, _, _, total = second
    return {"inventory": dict(sorted(files.items())), "inventory_sha256": manifest_digest(files),
            "files": len(files), "bytes": total, "capture_passes": 2}
