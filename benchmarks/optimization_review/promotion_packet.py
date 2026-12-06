"""Synthetic O02 promotion packet consistency review, never an authorization API."""
import hashlib
import json
import re

from review import pin, costs, COSTS

_PART = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,79}")
_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
# Deliberately restrict this fixture to benign, non-runtime experiment inputs.
_PREFIX = "fixtures/optimization/"
_PROTECTED = {"test", "tests", "verifier", "checks", "checks.py", "policy",
              "approval", "budget", "lease", "supervisor", "state", "runtime"}
_PINS = ("baseline_sha256", "candidate_sha256", "evaluator_sha256",
         "scope_sha256", "spec_sha256", "rollback_sha256", "plan_sha256")
_PLAN = {"baseline_sha256", "evaluator_sha256", "spec_sha256",
         "rollback_sha256", "allowed_paths", "budget"}
_PACKET = set(_PINS) | {"changes", "spent", "regression_pass", "reproduction_pass",
                        "regression_receipt_sha256", "reproduction_receipt_sha256",
                        "cleanup_clear", "rollback_rehearsed", "recovery_state",
                        "reviewer_id"}
_DECISION = {"packet_sha256", "baseline_sha256", "candidate_sha256",
             "scope_sha256", "decision", "owner_id"}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()


def path_ok(path):
    if not isinstance(path, str) or not path.startswith(_PREFIX) or len(path) > 200:
        return False
    parts = path.split("/")
    for part in parts:
        stem = part.lower().split(".")[0]
        if (not _PART.fullmatch(part) or part.endswith(".") or stem in _PROTECTED
                or stem.startswith("test_") or stem in {"con", "prn", "aux", "nul"}
                or re.fullmatch(r"(com|lpt)[0-9]", stem)):
            return False
    return len(parts) > 2


def paths_ok(paths):
    if not isinstance(paths, list) or not paths or not all(path_ok(p) for p in paths):
        return False
    keys = {p.lower() for p in paths}
    return len(keys) == len(paths) and not any(
        "/".join(p.split("/")[:i]) in keys for p in keys
        for i in range(1, len(p.split("/"))))


def _exact(obj, fields):
    return isinstance(obj, dict) and obj.keys() == fields


def review_packet(plan, packet, decision, *, current_baseline_sha256):
    """Return review blockers; even a matching synthetic packet has no authority.

    All inputs are declared fixture values. No Git, signatures, actual diff,
    ledger, cleanup or human identity is independently observed here.
    """
    blockers = []
    result = {"status": "blocked", "blockers": blockers, "promotion_authorized": False}
    if not _exact(plan, _PLAN) or not _exact(packet, _PACKET):
        blockers.append("malformed_plan_or_packet")
        return result
    if not all(pin(plan[k]) for k in _PLAN if k.endswith("_sha256")):
        blockers.append("malformed_plan_pins")
    if not all(pin(packet[k]) for k in _PINS):
        blockers.append("malformed_packet_pins")
    try:
        if packet["plan_sha256"] != digest(plan):
            blockers.append("plan_digest_mismatch")
    except (ValueError, TypeError, RecursionError):
        blockers.append("invalid_plan_serialization")
    for key in ("baseline_sha256", "evaluator_sha256", "spec_sha256", "rollback_sha256"):
        if packet[key] != plan[key]:
            blockers.append("pin_mismatch:" + key)
    if not pin(current_baseline_sha256) or current_baseline_sha256 != plan["baseline_sha256"]:
        blockers.append("stale_baseline")
    if packet["candidate_sha256"] == plan["baseline_sha256"]:
        blockers.append("unchanged_candidate")
    allowed = plan["allowed_paths"]
    if not paths_ok(allowed):
        blockers.append("invalid_scope")
    elif packet["scope_sha256"] != digest(sorted(allowed)):
        blockers.append("scope_digest_mismatch")
    changes = packet["changes"]
    if not paths_ok(changes):
        blockers.append("invalid_changed_paths")
    elif not paths_ok(allowed) or not set(changes) <= set(allowed):
        blockers.append("out_of_scope")
    if not costs(plan["budget"], positive=True) or not costs(packet["spent"]):
        blockers.append("invalid_budget")
    elif any(packet["spent"][k] > plan["budget"][k] for k in COSTS):
        blockers.append("budget_exceeded")
    for field in ("regression_pass", "reproduction_pass", "cleanup_clear", "rollback_rehearsed"):
        if packet[field] is not True:
            blockers.append("not_verified:" + field)
    for field in ("regression_receipt_sha256", "reproduction_receipt_sha256"):
        if not pin(packet[field]):
            blockers.append("missing_receipt:" + field)
    if packet["recovery_state"] != "settled":
        blockers.append("recovery_unresolved")
    reviewer = packet["reviewer_id"]
    if not isinstance(reviewer, str) or not _ID.fullmatch(reviewer):
        blockers.append("missing_declared_reviewer")
    if not _exact(decision, _DECISION):
        blockers.append("missing_or_malformed_decision")
    else:
        try:
            if decision["packet_sha256"] != digest(packet):
                blockers.append("decision_packet_mismatch")
        except (ValueError, TypeError, RecursionError):
            blockers.append("invalid_packet_serialization")
        for key in ("baseline_sha256", "candidate_sha256", "scope_sha256"):
            if decision[key] != packet[key]:
                blockers.append("decision_pin_mismatch:" + key)
        owner = decision["owner_id"]
        if not isinstance(owner, str) or not _ID.fullmatch(owner) or owner == reviewer:
            blockers.append("missing_or_nondistinct_declared_owner")
        if decision["decision"] != "approve_for_review":
            blockers.append("decision_not_approved_for_review")
    if not blockers:
        result["status"] = "consistent_declarations_review_required"
    return result
