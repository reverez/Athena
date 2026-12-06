"""Offline byte binding for proposed RIEF receipt adapters, not authentication."""
import hashlib
import json

from paired import (ARMS, digest, integer, matches, ID, SHA, strict_object,
                    reject_constant, summarize, validate_receipts)

_EXEC_SCHEMA = "athena.rief-execution-envelope/1"
_EVAL_SCHEMA = "athena.rief-evaluation-envelope/1"
_COMMON = {"pair_id", "arm", "run_id", "protocol_sha256", "workspace_sha256",
           "spec_sha256", "evaluator_sha256", "profile_sha256"}
_EXEC = _COMMON | {"schema", "started_utc_ms", "ended_utc_ms", "elapsed_ms",
                  "attempts", "interventions", "outcome", "candidate_sha256"}
_EVAL = _COMMON | {"schema", "candidate_sha256", "verdict", "reviewer_id",
                  "execution_receipt_sha256"}
_MAX_BYTES = 1024 * 1024
# Proposed clock consistency screen; actual clocks and tolerance need review.
_CLOCK_TOLERANCE_MS = 1000


def _read(blob_by_digest, expected):
    if not matches(SHA, expected):
        raise ValueError("invalid digest")
    raw = blob_by_digest.get(expected)
    if type(raw) is not bytes or not 0 < len(raw) <= _MAX_BYTES:
        raise ValueError("missing/oversized receipt bytes")
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("receipt byte digest mismatch")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=strict_object,
                      parse_constant=reject_constant)
    if type(data) is not dict:
        raise ValueError("receipt object required")
    return data


def _equal(value, expected):
    return type(value) is type(expected) and value == expected


def check(manifest, receipts, blob_by_digest):
    """Verify supplied original envelope bytes and declared within-pair order.

    Envelopes are a proposed adapter format, not existing runtime receipts.
    A matching byte digest proves consistency with declarations, not origin,
    execution, clock accuracy, evaluator independence or truthful contents.
    No filesystem reads, subprocesses, network, signing or authority.
    """
    structural = validate_receipts(manifest, receipts)
    if structural:
        return {"bound": False, "errors": structural}
    if not isinstance(blob_by_digest, dict):
        return {"bound": False, "errors": ["receipt byte map required"]}
    errors, intervals = [], {}
    for row in receipts:
        label = f"{row['pair_id']}/{row['arm']}"
        try:
            execution = _read(blob_by_digest, row["execution_receipt_sha256"])
            if execution.keys() != _EXEC or execution["schema"] != _EXEC_SCHEMA:
                raise ValueError("execution fields/schema mismatch")
            for k in _COMMON | {"elapsed_ms", "attempts", "interventions", "outcome", "candidate_sha256"}:
                if not _equal(execution[k], row[k]):
                    raise ValueError("execution binding:" + k)
            start, end = execution["started_utc_ms"], execution["ended_utc_ms"]
            if not integer(start, 1) or not integer(end, 1) or end <= start:
                raise ValueError("invalid UTC interval")
            if abs((end - start) - row["elapsed_ms"]) > _CLOCK_TOLERANCE_MS:
                raise ValueError("UTC/elapsed discrepancy")
            intervals[(row["pair_id"], row["arm"])] = (start, end)
            if row["verdict"] != "not_run":
                evaluation = _read(blob_by_digest, row["evaluator_receipt_sha256"])
                if evaluation.keys() != _EVAL or evaluation["schema"] != _EVAL_SCHEMA:
                    raise ValueError("evaluation fields/schema mismatch")
                for k in _COMMON | {"candidate_sha256", "verdict", "execution_receipt_sha256"}:
                    if not _equal(evaluation[k], row[k]):
                        raise ValueError("evaluation binding:" + k)
                if not matches(ID, evaluation["reviewer_id"]):
                    raise ValueError("missing declared reviewer")
        except (ValueError, RecursionError) as exc:
            errors.append(label + ": " + str(exc))

    for pair in manifest["pairs"]:
        first, second = ((pair["id"], arm) for arm in pair["arm_order"])
        if first in intervals and second in intervals:
            if intervals[first][1] > intervals[second][0]:
                errors.append(pair["id"] + ": declared arm order/overlap mismatch")
    complete = len(intervals) == len(manifest["pairs"]) * len(ARMS)
    if not complete:
        errors.append("missing complete execution intervals")
    return {"bound": not errors, "errors": errors}


def review_report(manifest, receipts, blob_by_digest):
    """Withhold quantitative comparison if byte binding or order fails."""
    result = check(manifest, receipts, blob_by_digest)
    if not result["bound"]:
        return {"status": "evidence_blocked_no_comparison", "evidence": result,
                "accounting": None}
    return {"status": "bound_declarations_review_required",
            "evidence": result, "accounting": summarize(manifest, receipts),
            "limitations": [
                "Receipt origin, reviewer independence, actual tools and clocks need external verification.",
                "This checks within-pair order only, not global inference leases or physical resource safety.",
                "No benchmark execution or milestone acceptance is established."
            ]}
