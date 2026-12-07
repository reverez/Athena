"""Lead-side self-development pipeline: one custody record from source capture to settlement review.

Composes the existing review-only steps of #104/#106/#108 (integrated in #110) in a fixed order, so that
each step's pins come from the one record produced before the live slot, never from the caller or from
the candidate's own outputs:

    prepare     pinned pack -> Git capture at the pack's own commit -> capture bound to the pack (revision and
                manifest) -> reviewed draft -> fresh staging -> staging review -> custody record
    check_copy  record -> the runtime's workspace/baseline copy checked against the record's pins
    settle      record -> baseline proven equal to the frozen source -> final task receipt review, and, with
                settlement evidence, the combined delivery/settlement review

The record holds pins only (no source bytes, no evaluator digest; the private reference is held as a hash
of its canonical form). The caller retains the record and its SHA-256 outside candidate custody and
passes both back; every entry point refuses a record whose pin differs.

This is reviewer tooling, not a runner. It never creates, publishes, runs or applies a task, starts
inference, cleans up, or authorizes anything: every result carries submission/publication/promotion
authorization false. The live task between check_copy and settle (tasks create/run through the managed
launcher) stays with the owner-authorized operator. Not covered here: the #97 pre-delivery history review
and full-inventory scope projection (scope_projection.project) until #97 is integrated, task-lock and
workspace custody, authenticated receipts, physical cleanup, Release A/T0 acceptance.
"""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (ROOT, ROOT / "benchmarks" / "selfdev_taskpack", ROOT / "benchmarks" / "selfdev_git_export",
           ROOT / "benchmarks" / "selfdev_settlement"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from taskpack import pack_digest, sha  # noqa: E402
from draft import build_reviewed_draft  # noqa: E402
from export import capture as git_capture  # noqa: E402
from materialize import stage  # noqa: E402
from runtime_handoff import review_staging, review_prepared_copy  # noqa: E402
from task_receipt import review_task_receipt  # noqa: E402
from composition import review_completed_slot  # noqa: E402

RECORD_SCHEMA = "athena.selfdev-custody-record.v1"
POLICY_KEYS = {"source_paths", "writable_paths", "check_ids", "max_agent_turns"}
SETTLEMENT_KEYS = {"session_raw", "session_pin", "observer_raw", "observer_pin", "receipt_path"}
HEX64 = set("0123456789abcdef")


class PipelineError(ValueError):
    """A binding between pipeline steps failed. Nothing after the failing step ran."""


def require(ok, message):
    if not ok:
        raise PipelineError(message)


def _is_sha(value):
    return isinstance(value, str) and len(value) == 64 and set(value) <= HEX64


def private_digest(private_reference):
    """SHA-256 of the canonical private reference, so the record never holds the evaluator pin itself."""
    require(isinstance(private_reference, dict), "private reference must be a dict")
    return hashlib.sha256(json.dumps(private_reference, sort_keys=True, separators=(",", ":"))
                          .encode("utf-8")).hexdigest()


def record_digest(record):
    return pack_digest(record)


def _check_record(record, record_sha256):
    require(isinstance(record, dict) and record.get("schema") == RECORD_SCHEMA, "not a custody record")
    require(_is_sha(record_sha256) and record_digest(record) == record_sha256,
            "custody record differs from its retained pin")


def prepare(pack, *, expected_pack_sha256, policy, check_registry, expected_registry_sha256,
            private_reference, repo, git, scratch_parent, capture=git_capture):
    """Capture, bind, draft and stage one reviewed task pack. Returns the custody record and its pin.

    policy: the reviewer's independently approved {"source_paths", "writable_paths", "check_ids",
    "max_agent_turns"}. The pack pin is checked before Git is queried; the capture is bound to the pack's
    own base commit and source manifest before anything is written; staging happens last.
    """
    require(isinstance(pack, dict) and _is_sha(expected_pack_sha256)
            and pack_digest(pack) == expected_pack_sha256, "task pack differs from its reviewed pin")
    require(isinstance(policy, dict) and set(policy) == POLICY_KEYS, "policy must name exactly "
            + ", ".join(sorted(POLICY_KEYS)))
    manifest = pack.get("source_sha256")
    require(isinstance(manifest, dict) and manifest, "pack has no source manifest")
    require(sorted(policy["source_paths"]) == sorted(manifest),
            "approved source paths differ from the pack's source manifest")
    base_sha = pack.get("base_sha")

    exported = capture(repo, git, base_sha, sorted(manifest))
    # The binding the integration contract did in its test: the capture must be of the pack's own
    # revision and reproduce the pack's own manifest. Never derive expectations from the capture.
    require(isinstance(exported, dict) and isinstance(exported.get("receipt"), dict)
            and exported["receipt"].get("base_sha") == base_sha, "source capture revision differs from the pack")
    require(exported.get("source_sha256") == manifest, "source capture differs from the pack's manifest")
    require(_is_sha(exported.get("receipt_sha256")), "source capture has no receipt pin")
    receipt_sha256 = exported["receipt_sha256"]

    reviewed = build_reviewed_draft(
        pack, exported["files"], expected_pack_sha256=expected_pack_sha256,
        allowed_source_paths=list(policy["source_paths"]), allowed_writable_paths=list(policy["writable_paths"]),
        allowed_check_ids=list(policy["check_ids"]), private_reference=private_reference,
        check_registry=check_registry, expected_registry_sha256=expected_registry_sha256,
        max_agent_turns=policy["max_agent_turns"])

    staged = stage(exported, scratch_parent, expected_commit=base_sha, expected_manifest=manifest,
                   expected_receipt_sha256=receipt_sha256)
    review_staging(staged, expected_root=staged["source_root"], expected_commit=base_sha,
                   expected_manifest=manifest, expected_receipt_sha256=receipt_sha256)

    record = {
        "schema": RECORD_SCHEMA,
        "pack_sha256": expected_pack_sha256,
        "registry_sha256": expected_registry_sha256,
        "draft_sha256": reviewed["draft_sha256"],
        "private_reference_sha256": private_digest(private_reference),
        "base_sha": base_sha,
        "source_sha256": dict(manifest),
        "source_receipt_sha256": receipt_sha256,
        "stage_root": staged["source_root"],
        "policy": {k: (sorted(v) if isinstance(v, list) else v) for k, v in policy.items()},
    }
    return {"status": "prepared_review_required", "record": record, "record_sha256": record_digest(record),
            "draft": reviewed["draft"], "staged": staged, "submission_authorized": False,
            "remaining": ["owner authorization of the live slot (Release A/T0)",
                          "task creation from the draft through the managed launcher, then check_copy",
                          "independent retention of the record and its pin outside candidate custody"]}


def check_copy(record, record_sha256, staged, *, workspace_root, baseline_root):
    """After the runtime copies the stage into a task workspace and baseline, check both against the record."""
    _check_record(record, record_sha256)
    report = review_prepared_copy(staged, expected_root=record["stage_root"], expected_commit=record["base_sha"],
                                  expected_manifest=record["source_sha256"],
                                  expected_receipt_sha256=record["source_receipt_sha256"],
                                  workspace_root=workspace_root, baseline_root=baseline_root)
    return {**report, "record_sha256": record_sha256}


def settle(record, record_sha256, pack, draft, private_reference, *, baseline, candidate,
           candidate_inventory_sha256, runtime_candidate_sha256, task_raw, task_pin, task_id,
           python_executable, delivery_artifacts, delivery_pins, settlement=None):
    """Review a finished task against the record. baseline/candidate: {path: bytes} observed by the reviewer.

    candidate_inventory_sha256 and runtime_candidate_sha256 must be observed from the same quiescent
    workspace by the reviewer, not taken from the candidate. With settlement (session/observer bytes and
    pins, receipt path) the combined delivery/settlement review runs; otherwise only the receipt review.
    """
    _check_record(record, record_sha256)
    require(pack_digest(pack) == record["pack_sha256"], "task pack differs from the record")
    require(isinstance(draft, dict) and pack_digest(draft) == record["draft_sha256"], "draft differs from the record")
    require(private_digest(private_reference) == record["private_reference_sha256"],
            "private reference differs from the record")
    require(isinstance(baseline, dict) and {p: sha(b) for p, b in baseline.items()} == record["source_sha256"],
            "baseline differs from the frozen source")
    policy = record["policy"]
    options = dict(
        pack_options=dict(expected_pack_sha256=record["pack_sha256"],
                          allowed_source_paths=list(policy["source_paths"]),
                          allowed_writable_paths=list(policy["writable_paths"]),
                          allowed_check_ids=list(policy["check_ids"]), private_reference=private_reference),
        draft=draft, expected_draft_sha256=record["draft_sha256"],
        expected_candidate_inventory_sha256=candidate_inventory_sha256,
        runtime_candidate_sha256=runtime_candidate_sha256,
        expected_python_executable=python_executable,
        delivery_artifacts=delivery_artifacts, delivery_pins=delivery_pins)
    if settlement is None:
        report = review_task_receipt(pack, baseline, candidate, task_raw=task_raw, task_pin=task_pin,
                                     expected_task_id=task_id, **options)
    else:
        require(isinstance(settlement, dict) and set(settlement) == SETTLEMENT_KEYS,
                "settlement evidence must name exactly " + ", ".join(sorted(SETTLEMENT_KEYS)))
        report = review_completed_slot(pack, baseline, candidate, task_raw=task_raw, task_pin=task_pin,
                                       expected_task_id=task_id, session_raw=settlement["session_raw"],
                                       session_pin=settlement["session_pin"],
                                       observer_raw=settlement["observer_raw"],
                                       observer_pin=settlement["observer_pin"],
                                       expected_receipt_path=settlement["receipt_path"], delivery_options=options)
    require(report.get("promotion_authorized") is False and report.get("cleanup_verified") is False,
            "a reviewer returned authority it must not grant")
    return {"status": "settled_review_required", "record_sha256": record_sha256, "task_id": task_id,
            "review": report, "settlement_reviewed": settlement is not None,
            "promotion_authorized": False, "cleanup_verified": False, "execution_authorized": False,
            "unresolved": ["#97 pre-delivery history review and full-inventory scope projection",
                           "authenticated receipts, task-lock and workspace custody",
                           "physical cleanup verification and independent reviewer verdict",
                           "owner promotion decision"]}
