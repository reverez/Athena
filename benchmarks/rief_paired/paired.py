"""Paired RIEF receipt analysis; pure offline accounting, not an evaluator."""
import argparse
import hashlib
import json
import statistics
import re
from pathlib import Path

SCHEMA = "athena.rief-paired/1"
ARMS = ("athena", "opus")
OUTCOMES = ("completed", "failed", "timeout", "aborted", "quota")
VERDICTS = ("pass", "fail", "not_run")
ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
SHA = re.compile(r"[0-9a-f]{64}")
PAIR = {"id", "stratum", "task_id", "seed", "workspace_sha256", "spec_sha256",
        "evaluator_sha256", "budget_ms", "attempt_cap", "arm_order"}
RECEIPT = {"pair_id", "arm", "run_id", "protocol_sha256", "workspace_sha256",
           "spec_sha256", "evaluator_sha256", "profile_sha256", "elapsed_ms",
           "attempts", "interventions", "outcome", "verdict", "candidate_sha256",
           "evaluator_receipt_sha256", "execution_receipt_sha256"}


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def integer(value, minimum=0):
    return type(value) is int and minimum <= value <= 10**15


def digest(obj):
    data = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")
    return hashlib.sha256(data).hexdigest()


def validate_manifest(manifest):
    if (not isinstance(manifest, dict)
            or set(manifest) != {"schema", "study_id", "profiles", "pairs"}
            or manifest["schema"] != SCHEMA):
        return ["invalid manifest fields/schema"]
    errors = []
    if not matches(ID, manifest["study_id"]):
        errors.append("invalid study_id")
    profiles = manifest["profiles"]
    if (not isinstance(profiles, dict) or set(profiles) != set(ARMS)
            or not all(matches(SHA, v) for v in profiles.values())):
        errors.append("invalid profile digests")
    pairs = manifest["pairs"]
    if not isinstance(pairs, list) or not pairs:
        return errors + ["pairs must be a nonempty list"]
    ids = set()
    for i, p in enumerate(pairs):
        prefix = f"pairs[{i}]"
        if not isinstance(p, dict) or set(p) != PAIR:
            errors.append(prefix + ": invalid fields")
            continue
        for name in ("id", "stratum", "task_id"):
            if not matches(ID, p[name]):
                errors.append(prefix + ": invalid " + name)
        if matches(ID, p["id"]):
            if p["id"] in ids:
                errors.append(prefix + ": duplicate pair id")
            ids.add(p["id"])
        for name in ("workspace_sha256", "spec_sha256", "evaluator_sha256"):
            if not matches(SHA, p[name]):
                errors.append(prefix + ": invalid " + name)
        for name, minimum in (("seed", 0), ("budget_ms", 1), ("attempt_cap", 1)):
            if not integer(p[name], minimum):
                errors.append(prefix + ": invalid " + name)
        if p["arm_order"] not in [list(ARMS), list(reversed(ARMS))]:
            errors.append(prefix + ": arm_order must contain both arms")
    return errors


def validate_receipts(manifest, receipts):
    errors = validate_manifest(manifest)
    if errors:
        return errors
    if not isinstance(receipts, list):
        return ["receipts must be a list"]
    planned = {p["id"]: p for p in manifest["pairs"]}
    protocol = digest(manifest)
    seen, runs = set(), set()
    for i, r in enumerate(receipts):
        prefix = f"receipts[{i}]"
        if not isinstance(r, dict) or set(r) != RECEIPT:
            errors.append(prefix + ": invalid fields")
            continue
        pid, arm = r["pair_id"], r["arm"]
        if not matches(ID, pid) or pid not in planned or arm not in ARMS:
            errors.append(prefix + ": unknown pair or arm")
            continue
        pair = planned[pid]
        if (pid, arm) in seen:
            errors.append(prefix + ": duplicate pair/arm")
        seen.add((pid, arm))
        if not matches(ID, r["run_id"]):
            errors.append(prefix + ": invalid run_id")
        elif r["run_id"] in runs:
            errors.append(prefix + ": duplicate run_id")
        else:
            runs.add(r["run_id"])
        pins = {k: pair[k] for k in ("workspace_sha256", "spec_sha256", "evaluator_sha256")}
        pins.update(protocol_sha256=protocol, profile_sha256=manifest["profiles"][arm])
        for key, expected in pins.items():
            if r[key] != expected:
                errors.append(prefix + ": pin mismatch " + key)
        for field in ("elapsed_ms", "attempts", "interventions"):
            if not integer(r[field], 1 if field == "elapsed_ms" else 0):
                errors.append(prefix + ": invalid " + field)
        if r["outcome"] not in OUTCOMES or r["verdict"] not in VERDICTS:
            errors.append(prefix + ": invalid outcome/verdict")
        if r["outcome"] == "completed" and r["attempts"] == 0:
            errors.append(prefix + ": completed run requires an attempt")
        if not matches(SHA, r["execution_receipt_sha256"]):
            errors.append(prefix + ": missing execution receipt digest")
        if r["verdict"] in ("pass", "fail"):
            for key in ("candidate_sha256", "evaluator_receipt_sha256"):
                if not matches(SHA, r[key]):
                    errors.append(prefix + ": missing " + key)
        elif r["verdict"] == "not_run":
            if r["evaluator_receipt_sha256"] is not None:
                errors.append(prefix + ": evaluator digest without verdict")
            if r["candidate_sha256"] is not None and not matches(SHA, r["candidate_sha256"]):
                errors.append(prefix + ": invalid candidate digest")
    return errors


def accepted(pair, r):
    return (r["outcome"] == "completed" and r["verdict"] == "pass"
            and r["elapsed_ms"] <= pair["budget_ms"] and r["attempts"] <= pair["attempt_cap"])


def summarize(manifest, receipts):
    errors = validate_receipts(manifest, receipts)
    if errors:
        raise ValueError("; ".join(errors))
    pairs = manifest["pairs"]
    by_key = {(r["pair_id"], r["arm"]): r for r in receipts}
    missing = [{"pair_id": p["id"], "arm": a} for p in pairs for a in ARMS
               if (p["id"], a) not in by_key]
    censored = [{"pair_id": r["pair_id"], "arm": r["arm"]} for r in receipts
                if r["outcome"] == "quota"]
    complete = not missing and not censored

    def group(group_pairs):
        arms = {}
        for arm in ARMS:
            rows = [(p, by_key[(p["id"], arm)]) for p in group_pairs if (p["id"], arm) in by_key]
            total = sum(r["elapsed_ms"] for p, r in rows)
            count = sum(accepted(p, r) for p, r in rows)
            arms[arm] = {
                "planned": len(group_pairs), "recorded": len(rows),
                "accepted": count, "candidate_pass": sum(r["verdict"] == "pass" for p, r in rows),
                "wall_ms": total,
                "accepted_per_hour": count * 3600000 / total if complete and total else None,
                "interventions": sum(r["interventions"] for p, r in rows),
                "budget_breaches": sum(r["elapsed_ms"] > p["budget_ms"] or
                                       r["attempts"] > p["attempt_cap"] for p, r in rows),
                "outcomes": {o: sum(r["outcome"] == o for p, r in rows) for o in OUTCOMES},
                "median_wall_ms": statistics.median(r["elapsed_ms"] for p, r in rows) if rows else None,
            }
        differences, time_differences = [], []
        if complete:
            for p in group_pairs:
                a, b = (by_key[(p["id"], arm)] for arm in ARMS)
                differences.append(int(accepted(p, a)) - int(accepted(p, b)))
                time_differences.append(a["elapsed_ms"] - b["elapsed_ms"])
        return {
            "arms": arms, "pairs": len(group_pairs),
            "paired_acceptance": {
                "athena_only": differences.count(1), "opus_only": differences.count(-1),
                "same": differences.count(0),
            } if complete else None,
            "median_paired_wall_delta_ms_athena_minus_opus": (
                statistics.median(time_differences) if time_differences else None),
        }

    return {
        "schema": SCHEMA, "study_id": manifest["study_id"], "protocol_sha256": digest(manifest),
        "status": "complete_receipts_review_required" if complete else "incomplete_no_comparison",
        "missing": missing, "quota_censored": sorted(censored, key=lambda r: (r["pair_id"], r["arm"])),
        "overall": group(pairs),
        "strata": {s: group([p for p in pairs if p["stratum"] == s])
                   for s in sorted({p["stratum"] for p in pairs})},
        "limitations": [
            "Receipt hashes and verdicts are declarations until independently verified.",
            "Arm order, wall time, actual tool/model conditions and independence require external review.",
            "Descriptive statistics only; no general intelligence or frontier parity conclusion.",
        ],
    }


def strict_object(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key: " + k)
        result[k] = v
    return result


def reject_constant(value):
    raise ValueError("invalid JSON constant: " + value)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=strict_object,
                      parse_constant=reject_constant)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("receipts", type=Path)
    args = parser.parse_args()
    try:
        report = summarize(load(args.manifest), load(args.receipts))
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
        return 0 if report["status"] == "complete_receipts_review_required" else 2
    except (OSError, ValueError, RecursionError) as exc:
        print(json.dumps({"errors": [str(exc)]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
