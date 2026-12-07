"""Offline self-development task-pack review; never dispatches or authorizes a task."""
import hashlib
import json
import re

SCHEMA = "athena.selfdev-taskpack/1"
SHA = re.compile(r"[0-9a-f]{64}")
GIT_SHA = re.compile(r"[0-9a-f]{40}")
ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}")
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
            *(f"lpt{i}" for i in range(1, 10))}
SENSITIVE_PARTS = {"state", "models", "runtimes", "receipts", "held-out", "held_out",
                   "credentials", "secrets", "hermes-home", "private", "keys", "hidden", "verifier",
                   "runtime", "node_modules", "venv", "__pycache__"}
SENSITIVE_NAMES = {"auth.json", "token.json", "credentials.json", "secrets.json",
                   "id_rsa", "id_ed25519"}
PROTECTED_WRITE_ROOTS = {"hermeslab", "scripts", "config", "factory", "benchmarks"}
MAX_FILES = 100
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
FIELDS = {"schema", "issue", "milestone", "claim", "base_sha", "stable_sha",
          "lane", "objective", "exclusions", "source_sha256", "writable_paths",
          "public_check_ids", "budget"}
PRIVATE_FIELDS = {"manifest_sha256", "evaluator_sha256", "reviewer_id"}
SOURCE_SUFFIXES = (".py", ".md", ".txt", ".json", ".toml", ".csv", ".yaml", ".yml")
STOP_CONDITIONS = ["supervisor warning or abort", "uncertain cleanup or recovery barrier",
                   "scope or baseline drift", "failed independent verification",
                   "operator cancellation", "time or attempt exhaustion", "ambiguous objective"]


class PackError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise PackError(message)


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pack_digest(pack):
    """Bind a reviewed JSON manifest; digest is not proof of trusted custody."""
    try:
        return sha(json.dumps(pack, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                              allow_nan=False).encode("ascii"))
    except (TypeError, ValueError, RecursionError, OverflowError) as exc:
        raise PackError("manifest not canonical JSON") from exc


def path_ok(path):
    if not isinstance(path, str) or not (0 < len(path) <= 180):
        return False
    parts = path.split("/")
    for part in parts:
        if (not matches(PART, part) or part.endswith(".")
                or part.lower().split(".")[0] in RESERVED
                or part.lower() in SENSITIVE_PARTS
                or part.lower() in SENSITIVE_NAMES
                or any(word in part.lower() for word in ("credential", "secret", "password", "private", "hidden", "heldout", "token"))
                or part.lower().endswith((".pem", ".key", ".pfx", ".p12", ".sqlite", ".sqlite3",
                                          ".db", ".gguf", ".bin", ".safetensors", ".log"))):
            return False
    return parts[-1].lower().endswith(SOURCE_SUFFIXES)


def paths(values, label):
    require(isinstance(values, (list, tuple)) and len(values) <= MAX_FILES, f"invalid {label}")
    require(all(path_ok(p) for p in values), f"unsupported or sensitive {label} path")
    folded = [p.lower() for p in values]
    require(len(folded) == len(set(folded)), f"duplicate/aliased {label} path")
    # Case-insensitive file/directory prefix conflict.
    keys = set(folded)
    require(not any("/".join(p.split("/")[:i]) in keys
                    for p in folded for i in range(1, len(p.split("/")))),
            f"file/directory collision in {label}")
    spellings = {}
    for name in values:
        parts = name.split("/")
        for i in range(1, len(parts)):
            folder = "/".join(parts[:i])
            spellings.setdefault(folder.lower(), set()).add(folder)
    require(all(len(v) == 1 for v in spellings.values()), f"case-aliased directory in {label}")
    return set(values)


def bounded_text(value, limit):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= limit and "\x00" not in value


def review_task_pack(pack, files, *, expected_pack_sha256,
                     allowed_source_paths, allowed_writable_paths, allowed_check_ids,
                     private_reference):
    """Review exact bytes and externally supplied allowlists.

    This is only a proposed initial D1/D2 profile. It does not read a filesystem,
    export a Git tree, inspect secrets semantically, launch commands or establish
    admission. The caller must be a trusted reviewer outside candidate control.
    """
    require(isinstance(pack, dict) and set(pack) == FIELDS and pack.get("schema") == SCHEMA,
            "invalid task-pack schema")
    require(matches(SHA, expected_pack_sha256) and pack_digest(pack) == expected_pack_sha256,
            "reviewer manifest pin mismatch")
    require(type(pack["issue"]) is int and pack["issue"] > 0, "invalid issue")
    require(matches(ID, pack["claim"]) and matches(ID, pack["milestone"]), "invalid claim/milestone")
    require(matches(GIT_SHA, pack["base_sha"]) and matches(GIT_SHA, pack["stable_sha"]),
            "invalid source/stable revision")
    require(pack["lane"] in ("D1", "D2"), "outside initial task lanes")
    require(bounded_text(pack["objective"], 2000), "invalid objective")
    exclusions = pack["exclusions"]
    require(isinstance(exclusions, list) and 1 <= len(exclusions) <= 12
            and all(bounded_text(x, 300) for x in exclusions), "invalid exclusions")
    require(isinstance(private_reference, dict) and set(private_reference) == PRIVATE_FIELDS
            and private_reference["manifest_sha256"] == expected_pack_sha256
            and matches(SHA, private_reference["evaluator_sha256"])
            and matches(ID, private_reference["reviewer_id"]), "invalid separate private evaluator reference")
    budget = pack["budget"]
    require(isinstance(budget, dict) and set(budget) == {
        "target_minutes", "hard_minutes", "attempts", "attended", "network", "apply_to_source"}, "invalid budget")
    require(all(type(budget[k]) is int for k in ("target_minutes", "hard_minutes", "attempts"))
            and 1 <= budget["target_minutes"] <= 30
            and budget["target_minutes"] <= budget["hard_minutes"] <= 45
            and 1 <= budget["attempts"] <= 2 and budget["attended"] is True
            and budget["network"] is False and budget["apply_to_source"] is False, "budget exceeds initial bounds")
    manifest = pack["source_sha256"]
    require(isinstance(manifest, dict) and 1 <= len(manifest) <= MAX_FILES, "invalid source manifest")
    approved_source = paths(allowed_source_paths, "reviewer source")
    actual_paths = paths(list(manifest), "manifest")
    require(actual_paths == approved_source, "source allowlist mismatch")
    require(all(matches(SHA, digest) for digest in manifest.values()), "invalid file digest")
    require(isinstance(files, dict) and set(files) == actual_paths, "source byte inventory mismatch")
    total = 0
    for name in sorted(actual_paths):
        raw = files[name]
        require(type(raw) is bytes and len(raw) <= MAX_FILE_BYTES, "invalid source byte size")
        total += len(raw)
        require(total <= MAX_TOTAL_BYTES, "source export byte budget exceeded")
        require(sha(raw) == manifest[name], "source byte digest mismatch")
        try:
            raw.decode("utf-8", errors="strict")
        except UnicodeError as exc:
            raise PackError("source export is not UTF-8 text") from exc
        require(b"\x00" not in raw, "binary source content refused")
    writable = paths(pack["writable_paths"], "writable")
    approved_write = paths(allowed_writable_paths, "reviewer writable")
    require(1 <= len(writable) <= 2 and writable == approved_write and writable <= actual_paths,
            "writable scope mismatch")
    for name in writable:
        parts = name.lower().split("/")
        require(parts[0] not in PROTECTED_WRITE_ROOTS, "sensitive implementation root excluded from initial profile")
        require(not any(p.startswith(("test_", "verify", "evaluator")) or p in ("tests", "test", "checks", "conftest.py", "checks.py", "check")
                        for p in parts), "acceptance/check files are not writable in initial profile")
        require(name.lower().endswith((".md", ".py", ".txt")), "unsupported writable file type")
        if pack["lane"] == "D1":
            require(name.lower().endswith((".md", ".txt")), "D1 profile is documentation-only")
    checks = pack["public_check_ids"]
    require(isinstance(checks, list) and 1 <= len(checks) <= 8
            and all(matches(ID, x) for x in checks) and len(set(checks)) == len(checks),
            "invalid public check references")
    require(isinstance(allowed_check_ids, (list, tuple)) and list(checks) == list(allowed_check_ids),
            "public checks differ from reviewer allowlist")
    # Deliberately construct a new brief; never forward the private evaluator pin,
    # actual check implementation, reviewer metadata, or arbitrary manifest fields.
    brief = {
        "issue": pack["issue"], "objective": pack["objective"], "exclusions": list(exclusions),
        "source_revision": pack["base_sha"], "writable_paths": sorted(writable),
        "public_check_ids": list(checks), "budget": dict(budget),
        "stop_conditions": list(STOP_CONDITIONS),
    }
    return {"status": "review_required", "execution_authorized": False,
            "manifest_sha256": expected_pack_sha256, "source_file_count": len(files),
            "source_bytes": total, "candidate_brief": brief,
            "unresolved": ["owner-approved Release A and attended task slot",
                           "claim and exact Git export custody",
                           "semantic source/secret review and trusted public checks",
                           "independent evaluator custody and live admission",
                           "operator review of scope and objective"]}
