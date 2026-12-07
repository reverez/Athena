"""Read-only prototype: bind one E01 baseline metric to an externally pinned ledger.

A successful binding is not independent evaluator verification or scientific acceptance.
All pins MUST originate in trusted custody, never from the candidate/run directory alone.
"""
import hashlib
import json
import math
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hermeslab.experiments import hashing, ledger

SHA = re.compile(r"[0-9a-f]{64}")
ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
MAX_BYTES = 8 * 1024 * 1024
MAX_RECORDS = 10000


class BindingError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise BindingError(message)


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def unique_object(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, "duplicate JSON key")
        out[key] = value
    return out


def nonfinite(_):
    raise BindingError("nonfinite JSON constant")


def bind_baseline_metric(raw, *, anchor, evaluation, metric, unit, observation_id):
    """Extract a v1-shaped seeded observation and explicit unverified obligations.

    Anchor fields are independently supplied: exact ledger byte digest, final hash,
    record count, experiment ID, externally assigned run ID, spec and evaluator pins.
    Only E01 v1.1.0 completed ledgers are supported. No file writes or repair.
    Metric/unit selection is trusted caller policy; units are not inferred from E01.
    """
    require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "invalid ledger byte size")
    require(isinstance(anchor, dict) and set(anchor) == {
        "ledger_sha256", "final_hash", "record_count", "experiment_id",
        "run_id", "spec_hash", "evaluator_pin"}, "invalid anchor fields")
    for key in ("ledger_sha256", "final_hash", "spec_hash", "evaluator_pin"):
        require(matches(SHA, anchor[key]), "invalid anchor digest")
    require(matches(ID, anchor["experiment_id"]) and matches(ID, anchor["run_id"]),
            "invalid anchor identifiers")
    require(type(anchor["record_count"]) is int and 3 <= anchor["record_count"] <= MAX_RECORDS,
            "invalid anchor count")
    require(type(evaluation) is int and evaluation > 0, "invalid evaluation ordinal")
    require(matches(ID, observation_id), "invalid observation ID")
    require(isinstance(metric, str) and 0 < len(metric) <= 128 and bool(metric.strip())
            and isinstance(unit, str) and 0 < len(unit) <= 128 and bool(unit.strip()),
            "invalid metric or unit")
    require(hashlib.sha256(raw).hexdigest() == anchor["ledger_sha256"], "ledger byte pin mismatch")
    require(raw.endswith(b"\n"), "ledger is not a complete newline-terminated snapshot")
    lines = raw[:-1].split(b"\n")
    require(len(lines) == anchor["record_count"], "ledger record count mismatch")
    try:
        records = [json.loads(line.decode("utf-8"), object_pairs_hook=unique_object,
                              parse_constant=nonfinite) for line in lines]
        require(all(isinstance(r, dict) and type(r.get("seq")) is int for r in records),
                "malformed record or sequence")
        require(not ledger.verify_records(records), "ledger chain invalid")
    except (UnicodeError, ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise BindingError("ledger decoding or chain validation failed") from exc
    header, final = records[0], records[-1]
    require(header.get("kind") == "header" and header.get("schema") == "hermeslab.experiment/1"
            and header.get("engine_version") == "1.1.0"
            and header.get("experiment") == anchor["experiment_id"], "unexpected header")
    require(header.get("spec_hash") == anchor["spec_hash"]
            and header.get("evaluator_pin") == anchor["evaluator_pin"], "header pins mismatch")
    spec = header.get("spec")
    require(isinstance(spec, dict) and hashing.json_hash(spec) == anchor["spec_hash"],
            "embedded spec pin mismatch")
    baseline_pin = header.get("baseline_pin")
    require(matches(SHA, baseline_pin) and isinstance(spec.get("baseline"), dict)
            and spec["baseline"].get("hash") == baseline_pin
            and isinstance(spec.get("evaluator"), dict)
            and spec["evaluator"].get("hash") == anchor["evaluator_pin"]
            and spec.get("id") == anchor["experiment_id"], "embedded spec identity mismatch")
    require(final.get("kind") == "final" and final.get("hash") == anchor["final_hash"]
            and sum(r.get("kind") == "final" for r in records) == 1
            and sum(r.get("kind") == "header" for r in records) == 1,
            "missing or mismatched unique final/header")
    require(final.get("evaluator_unchanged") is True
            and final.get("evaluator_hash_final") == anchor["evaluator_pin"],
            "final evaluator integrity not established")
    starts = [r for r in records if r.get("kind") == "evaluation-start"]
    require(all(type(r.get("evaluation")) is int and r["evaluation"] == i
                for i, r in enumerate(starts, 1))
            and type(final.get("evaluations")) is int
            and final["evaluations"] == len(starts), "reservation accounting mismatch")
    require(evaluation <= len(starts), "missing evaluation reservation")
    start = starts[evaluation-1]
    baselines = [r for r in records if r.get("kind") == "baseline"]
    require(len(baselines) == 1, "missing or ambiguous baseline")
    baseline = baselines[0]
    require(start.get("label") == "baseline" and start.get("tree_hash") == baseline_pin
            and type(start.get("seed")) is int and start["seq"] < baseline["seq"]
            and baseline.get("status") == "ok" and baseline.get("tree_hash") == baseline_pin,
            "baseline reservation/result mismatch")
    repeats = baseline.get("repeats")
    require(isinstance(repeats, list) and all(isinstance(r, dict) for r in repeats),
            "invalid repeat collection")
    selected = [r for r in repeats if type(r.get("evaluation")) is int
                and r["evaluation"] == evaluation]
    require(len(selected) == 1, "missing or ambiguous result for reservation")
    rep = selected[0]
    require(type(rep.get("seed")) is int and rep["seed"] == start["seed"]
            and rep.get("status") == "ok" and type(rep.get("returncode")) is int
            and rep["returncode"] == 0 and rep.get("timed_out") is False
            and rep.get("gates_passed") is True, "result is not a gate-passing repeat")
    require(all(rep.get(k) == baseline_pin for k in
                ("candidate_hash_before", "candidate_hash_after"))
            and all(rep.get(k) == anchor["evaluator_pin"] for k in
                    ("evaluator_hash_before", "evaluator_hash_after")),
            "repeat tree or evaluator pins mismatch")
    metrics = rep.get("metrics")
    require(isinstance(metrics, dict) and metric in metrics, "metric missing")
    value = metrics[metric]
    require(type(value) in (int, float) and (type(value) is int or math.isfinite(value)),
            "metric not finite numeric")
    return {
        "observation": {"id": observation_id, "run_id": anchor["run_id"],
                        "receipt_sha256": baseline["hash"], "metric": metric,
                        "value": value, "unit": unit, "seed": rep["seed"]},
        "binding": {"status": "ledger_bound_review_required",
                    "ledger_sha256": anchor["ledger_sha256"], "final_hash": anchor["final_hash"],
                    "record_count": anchor["record_count"], "spec_hash": anchor["spec_hash"],
                    "evaluation": evaluation, "reservation_seq": start["seq"],
                    "result_seq": baseline["seq"], "result_record_hash": baseline["hash"],
                    "evaluator_pin": anchor["evaluator_pin"], "candidate_pin": baseline_pin},
        "unresolved": ["external anchor custody", "raw evaluator result and execution authenticity",
                       "metric and unit interpretation", "scientific review"],
    }
