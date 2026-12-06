"""Pure offline source-only task-pack consistency validation. No execution."""
import hashlib
import json
import re
from pathlib import PurePosixPath

SCHEMA = "athena.self-development-pack/1"
SHA = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")
PART = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,79}")
FIELDS = {"schema", "task_id", "issue", "claim_id", "baseline_commit",
          "lane", "objective", "files", "writable_paths", "public_checks",
          "budget", "stop_conditions"}
PRIVATE = {"pack_sha256", "evaluator_sha256", "reviewer_id"}
BUDGET = {"attempts", "wall_seconds", "network", "apply_to_source"}
BLOCKED = {"state", "models", "runtime", "runtimes", "receipts", "secrets",
           "credentials", "hidden", "held-out", "held_out", "verifier",
           "node_modules", "venv", "__pycache__", "hermeslab", "scripts",
           "config", "policy", "approval", "lease", "supervisor"}
EXTENSIONS = {".py", ".md", ".txt", ".json", ".toml", ".csv"}
MAX_FILE = 256 * 1024
MAX_TOTAL = 2 * 1024 * 1024
MAX_FILES = 64


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(manifest):
    return sha(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True, allow_nan=False).encode("ascii"))


def matches(regex, value):
    return isinstance(value, str) and regex.fullmatch(value) is not None


def text(value, limit):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= limit


def path_ok(path):
    if not isinstance(path, str) or len(path) > 200:
        return False
    parts = path.split("/")
    for part in parts:
        name = part.lower()
        stem = name.split(".")[0]
        if (not PART.fullmatch(part) or name.endswith(".") or name in BLOCKED
                or stem in BLOCKED or stem in {"con", "prn", "aux", "nul"}
                or re.fullmatch(r"(com|lpt)[0-9]", stem)):
            return False
    p = PurePosixPath(path)
    return (p.suffix.lower() in EXTENSIONS
            and not any(word in p.name.lower() for word in
                        ("credential", "secret", "token", "password", "private", "heldout", "hidden")))


def paths_ok(paths):
    if not isinstance(paths, list) or not paths or not all(path_ok(p) for p in paths):
        return False
    folded = {p.lower() for p in paths}
    return len(folded) == len(paths) and not any(
        "/".join(p.split("/")[:i]) in folded for p in folded
        for i in range(1, len(p.split("/"))))


def writable_ok(path):
    p = PurePosixPath(path)
    return (p.suffix.lower() in {".py", ".md", ".txt"}
            and not any(x.lower() in {"test", "tests", "checks", "check"}
                        or x.lower().startswith("test_")
                        or x.lower() in {"conftest.py", "checks.py"}
                        for x in p.parts))


def validate(manifest, source_bytes, private_reference):
    """Check supplied in-memory bytes and manifest. No filesystem or command access.

    Trusted owner supplies a reviewed source-only snapshot and holds the
    private reference separately. Result cannot authorize task submission.
    """
    errors = []
    result = {"status": "blocked", "errors": errors, "dispatch_authorized": False}

    def need(ok, reason):
        if not ok:
            errors.append(reason)

    if not isinstance(manifest, dict) or manifest.keys() != FIELDS:
        errors.append("invalid_manifest_fields")
        return result
    need(manifest["schema"] == SCHEMA, "invalid_schema")
    for key in ("task_id", "claim_id"):
        need(matches(ID, manifest[key]), "invalid:" + key)
    need(type(manifest["issue"]) is int and 0 < manifest["issue"] <= 10**9, "invalid_issue")
    need(matches(COMMIT, manifest["baseline_commit"]), "invalid_baseline")
    need(manifest["lane"] in ("D1", "D2"), "unsupported_lane")
    need(text(manifest["objective"], 4096), "invalid_objective")

    files = manifest["files"]
    if (not isinstance(files, dict) or not 0 < len(files) <= MAX_FILES
            or not paths_ok(list(files)) or not all(matches(SHA, x) for x in files.values())):
        errors.append("invalid_file_inventory")
        return result
    if not isinstance(source_bytes, dict) or source_bytes.keys() != files.keys():
        errors.append("source_inventory_mismatch")
        return result
    total = 0
    for path, value in source_bytes.items():
        if type(value) is not bytes or len(value) > MAX_FILE:
            errors.append("invalid_source_bytes:" + path)
            continue
        total += len(value)
        need(sha(value) == files[path], "source_digest_mismatch:" + path)
        try:
            decoded = value.decode("utf-8")
            need("\x00" not in decoded, "binary_source:" + path)
        except UnicodeError:
            errors.append("invalid_utf8:" + path)
    need(total <= MAX_TOTAL, "total_source_budget")

    writable = manifest["writable_paths"]
    need(paths_ok(writable) and len(writable) <= 2 and set(writable) <= set(files)
         and all(writable_ok(p) for p in writable), "invalid_writable_scope")
    checks = manifest["public_checks"]
    need(isinstance(checks, list) and 0 < len(checks) <= 8
         and all(isinstance(c, list) and 0 < len(c) <= 16
                 and all(text(arg, 256) and "\x00" not in arg for arg in c) for c in checks),
         "invalid_public_check_declarations")
    stops = manifest["stop_conditions"]
    need(isinstance(stops, list) and 0 < len(stops) <= 16
         and all(text(x, 256) for x in stops), "invalid_stop_conditions")
    budget = manifest["budget"]
    need(isinstance(budget, dict) and budget.keys() == BUDGET
         and type(budget["attempts"]) is int and 1 <= budget["attempts"] <= 2
         and type(budget["wall_seconds"]) is int and 1 <= budget["wall_seconds"] <= 2700
         and budget["network"] is False and budget["apply_to_source"] is False,
         "invalid_declared_budget")
    try:
        pack_sha = digest(manifest)
    except (ValueError, TypeError, RecursionError):
        errors.append("invalid_manifest_serialization")
        return result
    need(isinstance(private_reference, dict) and private_reference.keys() == PRIVATE
         and private_reference["pack_sha256"] == pack_sha
         and matches(SHA, private_reference["evaluator_sha256"])
         and matches(ID, private_reference["reviewer_id"]), "invalid_private_reference")
    if not errors:
        result.update(status="consistent_pack_review_required", pack_sha256=pack_sha,
                      source_file_count=len(files), source_bytes=total)
    return result
