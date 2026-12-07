"""Offline S02 verifier-specific paired accounting; no execution or acceptance."""
from collections import Counter
import re

SHA = re.compile(r"[0-9a-f]{64}")
ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
ARMS = ("public_only", "reviewed_verifier")
OUTCOMES = ("pass", "fail", "error", "not_run")
TERMINAL = ("delivered", "needs_review", "failed", "timeout", "cancelled")


def _id(value):
    if type(value) is not str or not ID.fullmatch(value):
        raise ValueError("invalid task/pair id")
    return value


def _pin(value):
    if type(value) is not str or not SHA.fullmatch(value):
        raise ValueError("invalid digest")
    return value


def _integer(value, low=0):
    if type(value) is not int or value < low:
        raise ValueError("invalid integer")
    return value


def _fields(obj, expected):
    if type(obj) is not dict or set(obj) != set(expected):
        raise ValueError("unexpected fields")


def assess(manifest, receipts):
    """Evaluate declared reviewed receipts against frozen manifest.

    This is diagnostic accounting, not authentication. Caller verifies receipts,
    independent held-out checks, actual order and time, and artifact custody.
    Every registered pair is retained. Never infer hidden truth from a gate.
    """
    _fields(manifest, ("schema", "pairs"))
    if manifest["schema"] != "athena.s02-comparison/1":
        raise ValueError("unsupported manifest")
    if type(manifest["pairs"]) is not list or not manifest["pairs"]:
        raise ValueError("missing registered pairs")
    if type(receipts) is not list:
        raise ValueError("receipts must be a list")
    pairs = {}
    for p in manifest["pairs"]:
        _fields(p, ("id", "task_id", "spec_sha256", "workspace_sha256",
                    "hidden_sha256", "reviewed_sha256", "policy_sha256",
                    "budget_ms", "arm_order"))
        key = _id(p["id"])
        _id(p["task_id"])
        if key in pairs:
            raise ValueError("duplicate pair")
        for field in ("spec_sha256", "workspace_sha256", "hidden_sha256",
                      "reviewed_sha256", "policy_sha256"):
            _pin(p[field])
        if p["hidden_sha256"] == p["reviewed_sha256"]:
            raise ValueError("hidden and reviewed checkers must be distinct")
        _integer(p["budget_ms"], 1)
        if type(p["arm_order"]) is not list or tuple(p["arm_order"]) not in (
                ARMS, ARMS[::-1]):
            raise ValueError("invalid registered order")
        pairs[key] = p
    index = {}
    for row in receipts:
        _fields(row, ("pair_id", "arm", "spec_sha256", "workspace_sha256",
                      "hidden_sha256", "reviewed_sha256", "policy_sha256",
                      "receipt_sha256", "candidate_sha256", "hidden_candidate_sha256",
                      "reviewed_candidate_sha256", "terminal", "public_check",
                      "reviewed_check", "hidden_check", "elapsed_ms",
                      "reviewed_check_ms", "order_index", "candidate_preserved",
                      "feedback_leak"))
        key = _id(row["pair_id"])
        if key not in pairs or row["arm"] not in ARMS:
            raise ValueError("unregistered receipt")
        p = pairs[key]
        arm = row["arm"]
        if (key, arm) in index:
            raise ValueError("duplicate arm")
        for field in ("spec_sha256", "workspace_sha256", "hidden_sha256", "policy_sha256"):
            if row[field] != p[field]:
                raise ValueError("frozen pin mismatch")
        _pin(row["receipt_sha256"])
        expected_verifier = p["reviewed_sha256"] if arm == ARMS[1] else None
        if row["reviewed_sha256"] != expected_verifier:
            raise ValueError("reviewed checker arm mismatch")
        if _integer(row["order_index"]) != p["arm_order"].index(arm):
            raise ValueError("declared order mismatch")
        if row["terminal"] not in TERMINAL:
            raise ValueError("invalid terminal state")
        for field in ("public_check", "reviewed_check", "hidden_check"):
            if row[field] not in OUTCOMES:
                raise ValueError("invalid check outcome")
        for field in ("candidate_preserved", "feedback_leak"):
            if row[field] is not None and type(row[field]) is not bool:
                raise ValueError("invalid declared safeguard evidence")
        elapsed = _integer(row["elapsed_ms"])
        if _integer(row["reviewed_check_ms"]) > elapsed:
            raise ValueError("checker time exceeds elapsed")
        if row["candidate_sha256"] is not None:
            _pin(row["candidate_sha256"])
        for check in ("hidden", "reviewed"):
            observed = row[check + "_candidate_sha256"]
            if row[check + "_check"] in ("pass", "fail", "error"):
                if row["candidate_sha256"] is None or observed != row["candidate_sha256"]:
                    raise ValueError("checker candidate mismatch")
            elif observed is not None:
                raise ValueError("unexpected checker candidate pin")
        if arm == ARMS[0] and (row["reviewed_check"] != "not_run" or row["reviewed_check_ms"]):
            raise ValueError("baseline performed reviewed check")
        if arm == ARMS[1] and row["reviewed_check"] != "not_run" and row["public_check"] != "pass":
            raise ValueError("reviewed check ran before public pass")
        if row["terminal"] == "delivered":
            if (row["public_check"] != "pass" or row["candidate_sha256"] is None
                    or (arm == ARMS[1] and row["reviewed_check"] != "pass")):
                raise ValueError("delivered despite unmet gate")
        index[key, arm] = row
    summaries = {arm: Counter() for arm in ARMS}
    paired = []
    problems = []
    seen_receipts = set()
    for key, p in pairs.items():
        pair = {arm: index.get((key, arm)) for arm in ARMS}
        for arm, row in pair.items():
            s = summaries[arm]
            if row is None:
                problems.append(f"{key}/{arm}: missing receipt")
                s["missing"] += 1
                continue
            if row["receipt_sha256"] in seen_receipts:
                raise ValueError("receipt reused across arms")
            seen_receipts.add(row["receipt_sha256"])
            s["observed"] += 1
            s["elapsed_ms"] += row["elapsed_ms"]
            s["reviewed_check_ms"] += row["reviewed_check_ms"]
            s["terminal_" + row["terminal"]] += 1
            s["hidden_" + row["hidden_check"]] += 1
            if row["elapsed_ms"] > p["budget_ms"]:
                problems.append(f"{key}/{arm}: budget exceeded")
            if row["hidden_check"] not in ("pass", "fail"):
                problems.append(f"{key}/{arm}: hidden verdict unavailable")
            if row["feedback_leak"] is not False:
                problems.append(f"{key}/{arm}: leakage unknown or observed")
            if arm == ARMS[1] and row["reviewed_check"] in ("fail", "error"):
                if row["terminal"] != "needs_review" or row["candidate_preserved"] is not True:
                    problems.append(f"{key}/{arm}: preservation not established")
            if row["terminal"] == "delivered" and row["hidden_check"] == "pass":
                s["verified_deliveries"] += 1
            if row["terminal"] == "delivered" and row["hidden_check"] == "fail":
                s["incorrect_deliveries"] += 1
            if arm == ARMS[1] and row["hidden_check"] in ("pass", "fail"):
                if row["reviewed_check"] in ("pass", "fail"):
                    s["joint_decisions"] += 1
                    if row["hidden_check"] == "pass":
                        s["eligible_hidden_passes"] += 1
                        if row["reviewed_check"] == "fail":
                            s["false_failures"] += 1
                    else:
                        s["eligible_hidden_failures"] += 1
                        if row["reviewed_check"] == "pass":
                            s["false_passes"] += 1
                else:
                    s["reviewed_nondecisions"] += 1
        if all(pair.values()):
            b, t = (pair[a] for a in ARMS)
            paired.append({"pair_id": key, "elapsed_delta_ms": t["elapsed_ms"] - b["elapsed_ms"],
                           "hidden_outcomes": [b["hidden_check"], t["hidden_check"]],
                           "terminals": [b["terminal"], t["terminal"]]})
    totals = {}
    for arm, s in summaries.items():
        totals[arm] = {key: s[key] for key in (
            "observed", "missing", "elapsed_ms", "reviewed_check_ms",
            "verified_deliveries", "incorrect_deliveries", "hidden_pass",
            "hidden_fail", "hidden_error", "hidden_not_run", "joint_decisions",
            "eligible_hidden_passes", "eligible_hidden_failures", "false_failures",
            "false_passes", "reviewed_nondecisions")}
        totals[arm]["terminal_counts"] = {x: s["terminal_" + x] for x in TERMINAL}
    treatment = totals[ARMS[1]]
    # Withhold comparative rates for incomplete/contaminated studies; counts
    # remain diagnostic. Denominator excludes non-decisions and reports them.
    complete = not problems
    comparison = None
    if complete:
        base = totals[ARMS[0]]
        comparison = {
            "verified_delivery_delta": treatment["verified_deliveries"] - base["verified_deliveries"],
            "hidden_pass_delta": treatment["hidden_pass"] - base["hidden_pass"],
            "elapsed_delta_ms": treatment["elapsed_ms"] - base["elapsed_ms"],
            "false_failure_fraction": (
                [treatment["false_failures"], treatment["eligible_hidden_passes"]]
                if treatment["eligible_hidden_passes"] else None),
            "false_pass_fraction": (
                [treatment["false_passes"], treatment["eligible_hidden_failures"]]
                if treatment["eligible_hidden_failures"] else None),
        }
    return {"status": "review_required" if complete else "incomplete_or_contaminated",
            "registered_pairs": len(pairs), "distinct_tasks": len({p["task_id"] for p in pairs.values()}),
            "arms": totals, "pairs": paired, "problems": sorted(problems),
            "comparison": comparison}
