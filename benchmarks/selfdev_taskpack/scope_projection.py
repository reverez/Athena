"""Review-only bridge between full scoped inventory and source-only delivery."""
import json

from delivery import require, runtime_digest_for_inventory
from taskpack import matches, SHA, pack_digest, sha, review_task_pack

CONTEXT = ".hermeslab/context.md"
MAX_CONTEXT = 5 * 2**20


def full_digest(files):
    """Match #97 scope_audit.manifest_digest's sorted path/hash row format."""
    rows = sorted((name, sha(raw)) for name, raw in files.items())
    return sha(json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode("ascii"))


def project(pack, baseline, before_delivery, after_delivery, *,
            pack_options, history_report, expected_history_sha256,
            expected_task_id, expected_plan_sha256, expected_inspect_sha256,
            context_bytes, expected_context_sha256, expected_runtime_sha256):
    """Project only the known coordinator context after complete inventory review.

    A trusted caller must have already run the actual #97 scope history review
    at a settled pre-delivery boundary, independently retained its report/pins
    and context bytes, and captured both full inventories under custody.
    This function cannot establish their origin, completeness or quiescence.
    """
    review_task_pack(pack, baseline, **pack_options)
    require(CONTEXT not in baseline, "baseline must exclude coordinator context")
    require(all(matches(SHA, x) for x in (expected_history_sha256,
            expected_plan_sha256, expected_inspect_sha256, expected_context_sha256,
            expected_runtime_sha256)), "external digest pins required")
    require(isinstance(expected_task_id, str) and bool(expected_task_id),
            "expected task identity required")
    require(type(context_bytes) is bytes and 0 < len(context_bytes) <= MAX_CONTEXT
            and sha(context_bytes) == expected_context_sha256,
            "independent context bytes mismatch")
    for observed in (before_delivery, after_delivery):
        require(isinstance(observed, dict)
                and observed.keys() == baseline.keys() | {CONTEXT}
                and all(type(raw) is bytes for raw in observed.values()),
                "full inventory contains missing or unclassified paths")
        require(observed[CONTEXT] == context_bytes, "coordinator context changed")
    require(before_delivery == after_delivery, "full inventory changed after history review")
    require(isinstance(history_report, dict)
            and pack_digest(history_report) == expected_history_sha256,
            "history report pin mismatch")
    full_pin = full_digest(before_delivery)
    require(history_report.get("status") == "history_consistent_review_required"
            and history_report.get("inspect_status") == "initial_transition_matched"
            and history_report.get("task_id") == expected_task_id
            and history_report.get("plan_sha256") == expected_plan_sha256
            and history_report.get("inspect_sha256") == expected_inspect_sha256
            and history_report.get("candidate_sha256") == full_pin,
            "history does not bind full reviewed inventory")
    # Initial pilot aligns with #97's one successful scoped agent attempt.
    require(type(history_report.get("attempts")) is int
            and history_report["attempts"] == 1
            and history_report.get("settled_scoped_steps") == ["implement"]
            and history_report.get("pending_scoped_steps") == [],
            "unsupported attempt history")
    require(all(history_report.get(key) is False for key in
                ("resume_authorized", "retry_authorized", "delivery_authorized",
                 "task_state_authorized", "execution_authorized")),
            "unexpected history authority")
    candidate = {name: after_delivery[name] for name in baseline}
    changed = {name for name in baseline if candidate[name] != baseline[name]}
    require(bool(changed) and changed <= set(pack["writable_paths"]),
            "source change outside reviewed scope")
    require(runtime_digest_for_inventory(candidate) == expected_runtime_sha256,
            "native candidate digest mismatch")
    return {"status": "source_projection_review_required", "task_id": expected_task_id,
            "history_sha256": expected_history_sha256, "plan_sha256": expected_plan_sha256,
            "inspect_sha256": expected_inspect_sha256, "context_sha256": expected_context_sha256,
            "full_inventory_sha256": full_pin,
            "candidate_inventory_sha256": pack_digest({p: sha(v) for p,v in candidate.items()}),
            "runtime_candidate_sha256": expected_runtime_sha256, "candidate": candidate,
            "delivery_authorized": False, "promotion_authorized": False}
