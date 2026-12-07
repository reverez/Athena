"""Bounded, read-only inventory of a trusted, quiescent workspace.

This deliberately refuses unsupported filesystem objects instead of skipping them.
It is a net-change observation utility, not an adversarial filesystem sandbox.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat

from .scope_audit import ScopeError, inventory_paths, manifest_digest, path_parts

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


ERROR_HANDLE_EOF = 38


def extra_streams(path):
    """Named (alternate) data streams on a file or directory; NTFS only, empty elsewhere.

    The content inventory covers only the default stream, and the native workspace copy carries named
    streams along, so a hidden stream would travel unreviewed. Fails closed if streams cannot be listed.
    """
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    class FindStreamData(ctypes.Structure):
        _fields_ = [("StreamSize", ctypes.c_longlong), ("cStreamName", ctypes.c_wchar * 296)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.FindFirstStreamW.restype = wintypes.HANDLE
    k32.FindFirstStreamW.argtypes = (wintypes.LPCWSTR, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    k32.FindNextStreamW.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
    k32.FindClose.argtypes = (wintypes.HANDLE,)
    data = FindStreamData()
    handle = k32.FindFirstStreamW(str(path), 0, ctypes.byref(data), 0)
    if handle in (None, wintypes.HANDLE(-1).value):
        if ctypes.get_last_error() == ERROR_HANDLE_EOF:
            return []
        raise ScopeError("data streams could not be listed")
    names = []
    try:
        while True:
            names.append(data.cStreamName)
            if not k32.FindNextStreamW(handle, ctypes.byref(data)):
                if ctypes.get_last_error() != ERROR_HANDLE_EOF:
                    raise ScopeError("data streams could not be listed")
                break
    finally:
        k32.FindClose(handle)
    return [n for n in names if n != "::$DATA"]


def plain(st):
    return not (stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & REPARSE)


def identity(st):
    # Do not use atime, which can change solely because of our reads.
    return (st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_size,
            st.st_mtime_ns, st.st_ctime_ns, getattr(st, "st_file_attributes", 0))


def same_file(path_stat, handle_stat):
    # Windows path and descriptor stat calls can expose different timestamps
    # or attributes immediately after a write. Compare object identity and
    # length across views, and check all metadata within each view separately.
    if not plain(path_stat) or not plain(handle_stat):
        return False
    if not all(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 for s in (path_stat, handle_stat)):
        return False
    if os.name != "nt":
        return identity(path_stat) == identity(handle_stat)
    return (path_stat.st_dev, path_stat.st_ino, path_stat.st_size) == (
        handle_stat.st_dev, handle_stat.st_ino, handle_stat.st_size)


def directory_identity(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_mtime_ns, st.st_ctime_ns,
            getattr(st, "st_file_attributes", 0))


def assert_dir(path):
    st = path.lstat()
    if not plain(st) or not stat.S_ISDIR(st.st_mode):
        raise ScopeError("workspace directory is a link, reparse point or non-directory")
    return st


def no_streams(path):
    if extra_streams(path):
        raise ScopeError("alternate data stream in workspace")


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
        if not same_file(st, before):
            raise ScopeError("file changed before capture")
        while True:
            block = os.read(fd, min(1 << 20, max_bytes - count + 1))
            if not block:
                break
            count += len(block)
            if count > max_bytes:
                raise ScopeError("inventory byte budget exceeded")
            h.update(block)
        if count != before.st_size or identity(os.fstat(fd)) != identity(before):
            raise ScopeError("file changed during capture")
    finally:
        os.close(fd)
    after = path.lstat()
    if identity(after) != identity(st) or not same_file(after, before):
        raise ScopeError("file changed after capture")
    return h.hexdigest(), count, (identity(st), identity(before))


def capture_once(root, limits):
    check_root(root)
    files, metadata, directories, all_paths = {}, {}, {}, {}
    total = 0
    stack = [root]
    while stack:
        folder = stack.pop()
        initial = assert_dir(folder)
        no_streams(folder)
        rel_dir = folder.relative_to(root).as_posix()
        directories[rel_dir] = directory_identity(initial)
        with os.scandir(folder) as entries:
            for entry in entries:
                path = Path(entry.path)
                rel = path.relative_to(root).as_posix()
                # Validate directories too, including empty ones, and avoid
                # accumulating an unbounded scandir listing.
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
                no_streams(path)
                if stat.S_ISDIR(st.st_mode):
                    stack.append(path)
                else:
                    if len(files) >= limits.max_files:
                        raise ScopeError("inventory file-count budget exceeded")
                    digest, size, file_identity = read_file(path, st, min(limits.max_file_bytes,
                                                          limits.max_total_bytes - total))
                    total += size
                    files[rel] = digest
                    metadata[rel] = file_identity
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
