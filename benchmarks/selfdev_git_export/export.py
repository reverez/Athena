"""Read-only source capture from an approved, complete local Git object database.

No worktree reads, writes, checkout, archive extraction, task dispatch or authorization.
Use only a trusted Git binary, repository and independently approved source path list.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

COMMIT = re.compile(r"[0-9a-f]{40}")
PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}")
DEVICES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
           *(f"lpt{i}" for i in range(1, 10))}
DENIED = {"state", "models", "runtimes", "receipts", "held-out", "held_out",
          "credentials", "secrets", "private", "keys", "hermes-home",
          "auth.json", "token.json", "credentials.json", "secrets.json", "id_rsa", "id_ed25519"}
DENIED_SUFFIXES = (".pem", ".key", ".pfx", ".p12", ".db", ".sqlite", ".sqlite3",
                   ".gguf", ".bin", ".safetensors", ".log")
MAX_FILES = 100
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024


class ExportError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise ExportError(message)


def approved_paths(paths):
    require(isinstance(paths, (list, tuple)) and 1 <= len(paths) <= MAX_FILES,
            "invalid approved source count")
    folded = set()
    for name in paths:
        require(isinstance(name, str) and 0 < len(name) <= 180, "invalid source path")
        parts = name.split("/")
        require(all(PART.fullmatch(p) and not p.endswith(".")
                    and p.lower().split(".")[0] not in DEVICES
                    and p.lower() not in DENIED and not p.lower().endswith(DENIED_SUFFIXES)
                    for p in parts), "unsupported or sensitive source path")
        key = name.lower()
        require(key not in folded, "case-aliased source path")
        folded.add(key)
    require(not any("/".join(p.split("/")[:i]) in folded
                    for p in folded for i in range(1, len(p.split("/")))),
            "file/directory path collision")
    spellings = {}
    for name in paths:
        parts = name.split("/")
        for i in range(1, len(parts)):
            folder = "/".join(parts[:i])
            spellings.setdefault(folder.lower(), set()).add(folder)
    require(all(len(v) == 1 for v in spellings.values()), "case-aliased source directory")
    return sorted(paths)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def blob_oid(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\x00" + raw).hexdigest()


def capture(repo, git, commit, paths):
    """Return a byte map and digest-bound manifest, not an execution decision.

    The full commit SHA and source path allowlist come from the external reviewer.
    Git objects are read rather than potentially dirty, filtered or linked worktree files.
    SHA-1 Git repositories only. Blob size is checked before requesting its contents.
    """
    require(isinstance(commit, str) and COMMIT.fullmatch(commit), "full pinned commit required")
    names = approved_paths(paths)
    root = Path(repo)
    executable = Path(git)
    require(root.is_absolute() and root.is_dir(), "trusted absolute repository required")
    require(executable.is_absolute() and executable.is_file(), "trusted absolute Git executable required")
    # Prevent inherited Git overrides (index, alternate repo, object replacement,
    # injected config, etc.). This is not a process or network security boundary.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
               GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1")

    def run(*args):
        try:
            proc = subprocess.run([str(executable), "--no-replace-objects", "--literal-pathspecs",
                                   "-c", "protocol.allow=never", "-C", str(root), *args],
                                  env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ExportError("Git object query failed or timed out") from exc
        require(proc.returncode == 0, "Git object query failed")
        return proc.stdout

    require(run("rev-parse", "--show-object-format").strip() == b"sha1", "unsupported Git object format")
    require(run("cat-file", "-t", commit).strip() == b"commit", "pin is not a commit object")
    files, records, total = {}, [], 0
    for name in names:
        row = run("ls-tree", "-z", "--full-tree", commit, "--", name)
        require(row.endswith(b"\x00") and row.count(b"\x00") == 1,
                "approved path absent or ambiguous in pinned tree")
        fields = row[:-1].split(b"\t", 1)
        require(len(fields) == 2 and fields[1] == name.encode("ascii"), "tree path mismatch")
        metadata = fields[0].split()
        require(len(metadata) == 3 and metadata[0] in (b"100644", b"100755")
                and metadata[1] == b"blob", "nonregular Git tree entry refused")
        oid = metadata[2].decode("ascii")
        require(COMMIT.fullmatch(oid), "invalid Git blob identity")
        size_raw = run("cat-file", "-s", oid).strip()
        require(size_raw.isdigit() and len(size_raw) <= 12, "invalid blob size")
        size = int(size_raw)
        require(size <= MAX_FILE_BYTES and total + size <= MAX_TOTAL_BYTES, "source byte cap exceeded")
        raw = run("cat-file", "blob", oid)
        require(len(raw) == size and blob_oid(raw) == oid, "Git blob size or object digest mismatch")
        try:
            raw.decode("utf-8", errors="strict")
        except UnicodeError as exc:
            raise ExportError("source blob is not UTF-8 text") from exc
        require(b"\x00" not in raw, "binary source blob refused")
        files[name] = raw
        total += size
        records.append({"path": name, "mode": metadata[0].decode("ascii"), "blob_oid": oid,
                        "bytes": size, "sha256": sha256(raw)})
    receipt = {"schema": "athena.selfdev-git-source/1", "base_sha": commit,
               "files": records, "total_bytes": total}
    receipt_hash = sha256(json.dumps(receipt, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode("ascii"))
    return {"status": "review_required", "execution_authorized": False,
            "files": files, "source_sha256": {r["path"]: r["sha256"] for r in records},
            "receipt": receipt, "receipt_sha256": receipt_hash}
