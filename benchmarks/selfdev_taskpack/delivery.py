"""Offline candidate-return evidence review; never applies or executes a patch."""
import difflib
import json
from pathlib import Path

from taskpack import PackError, review_task_pack, pack_digest, sha, matches, SHA, MAX_FILE_BYTES, MAX_TOTAL_BYTES


def require(ok, reason):
    if not ok:
        raise PackError(reason)


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise PackError("duplicate artifact key")
        result[k] = v
    return result


def constant(value):
    raise PackError("nonfinite JSON value")


def read_json(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=constant)
    except (ValueError, RecursionError) as exc:
        raise PackError("invalid artifact JSON") from exc


def runtime_digest_for_inventory(candidate):
    """Mirror tasks.candidate_digest for the admitted complete source byte map.

    The runtime sorts native Path objects by components, not POSIX strings.
    Use the same native ordering as the candidate's execution host (Windows).
    Pack validation excludes hidden metadata, bytecode and aliased file names.
    The caller must still establish complete inventory custody.
    """
    manifest = [(name, sha(candidate[name])) for name in sorted(candidate, key=Path)]
    return sha(json.dumps(manifest, ensure_ascii=True, separators=(",", ":")).encode())


def review_delivery(pack, baseline, candidate, *, pack_options, draft,
                    expected_draft_sha256, expected_candidate_inventory_sha256,
                    runtime_candidate_sha256, artifacts, artifact_pins):
    """Bind exact original delivery bytes to reviewer-observed candidate bytes.

    The reviewer supplies independent pack/draft/inventory pins and runtime
    candidate digest from the same quiescent workspace. The runtime digest is
    recomputed from these exact candidate bytes using native Path ordering.
    No custody, authenticity or actual run is established by this function.
    Initial profile is deliberately restricted to LF text edits.
    """
    review_task_pack(pack, baseline, **pack_options)
    require(isinstance(draft, dict) and matches(SHA, expected_draft_sha256)
            and pack_digest(draft) == expected_draft_sha256, "draft pin mismatch")
    require(draft.get("objective") == pack["objective"]
            and draft.get("workflow") == "feature" and draft.get("mode") == "supervised",
            "draft contract mismatch")
    require(isinstance(candidate, dict) and candidate.keys() == baseline.keys(),
            "candidate inventory changed")
    require(all(type(v) is bytes and len(v) <= MAX_FILE_BYTES for v in candidate.values())
            and sum(map(len, candidate.values())) <= MAX_TOTAL_BYTES,
            "candidate byte budget exceeded")
    inventory = {k: sha(v) for k, v in candidate.items()}
    inventory_pin = pack_digest(inventory)
    require(matches(SHA, expected_candidate_inventory_sha256)
            and inventory_pin == expected_candidate_inventory_sha256,
            "candidate inventory pin mismatch")
    require(matches(SHA, runtime_candidate_sha256)
            and runtime_digest_for_inventory(candidate) == runtime_candidate_sha256,
            "runtime candidate digest differs from reviewed inventory")
    changed = [p for p in sorted(baseline) if baseline[p] != candidate[p]]
    require(bool(changed) and set(changed) <= set(pack["writable_paths"]),
            "no changes or scope violation")
    steps = draft.get("steps")
    require(isinstance(steps, list) and all(isinstance(s, dict) for s in steps),
            "invalid draft steps")
    agents = [s for s in steps if s.get("kind") == "agent"]
    require(len(agents) == 1 and agents[0].get("allowed_files") == sorted(pack["writable_paths"]),
            "draft scope mismatch")
    patch = []
    for path in changed:
        old, new = baseline[path], candidate[path]
        require(all(b"\r" not in v and b"\x00" not in v and (not v or v.endswith(b"\n"))
                    for v in (old, new)), "unsupported newline/binary change")
        try:
            lines = [v.decode("utf-8").splitlines(keepends=True) for v in (old, new)]
        except UnicodeError as exc:
            raise PackError("non-UTF8 candidate") from exc
        patch.extend(difflib.unified_diff(*lines, "a/" + path, "b/" + path))
    expected_patch = "".join(patch).encode("utf-8")
    require(bool(expected_patch), "empty regenerated patch")
    names = {"changes.patch", "changed-files.json", "independent-result.json"}
    require(isinstance(artifacts, dict) and artifacts.keys() == names
            and isinstance(artifact_pins, dict) and artifact_pins.keys() == names,
            "missing or extra delivery artifacts")
    for name in names:
        raw = artifacts[name]
        require(type(raw) is bytes and 0 < len(raw) <= 8 * MAX_TOTAL_BYTES
                and matches(SHA, artifact_pins[name]) and sha(raw) == artifact_pins[name],
                "artifact byte pin mismatch:" + name)
    # pathlib.write_text may translate LF to CRLF on Windows. Only accept
    # exactly one of these two deterministic encodings of the same patch.
    require(artifacts["changes.patch"] in
            (expected_patch, expected_patch.replace(b"\n", b"\r\n")),
            "patch does not match observed changes")
    require(read_json(artifacts["changed-files.json"]) ==
            [{"path": p, "status": "modified"} for p in changed],
            "changed-files manifest mismatch")
    verdict = read_json(artifacts["independent-result.json"])
    require(isinstance(verdict, dict) and verdict.get("all_passed") is True
            and type(verdict.get("returncode")) is int and verdict["returncode"] == 0
            and verdict.get("sha256") == pack_options["private_reference"]["evaluator_sha256"]
            and matches(SHA, runtime_candidate_sha256)
            and verdict.get("candidate_sha256") == runtime_candidate_sha256,
            "independent verdict mismatch")
    return {"status": "delivery_review_required", "promotion_authorized": False,
            "manifest_sha256": pack_options["expected_pack_sha256"],
            "draft_sha256": expected_draft_sha256,
            "candidate_inventory_sha256": inventory_pin,
            "runtime_candidate_sha256": runtime_candidate_sha256,
            "changed_paths": changed,
            "artifact_sha256": dict(artifact_pins)}
