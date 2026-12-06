"""Read-only R02 receipt binding scaffold; not an acceptance authority."""
import hashlib
import json
import math
import re
from fractions import Fraction

SHA = re.compile(r"[0-9a-f]{64}")
ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
MAX_BYTES = 65536
MAX_DIGITS = 1200
METRIC_FIELDS = {"cards", "riffles", "numerator", "denominator", "exact_match"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    # Matches hermeslab.experiments.hashing.canonical for valid finite JSON.
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj


def _reject_constant(text):
    raise ValueError("nonfinite constant")


def _parse(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("expected bounded bytes")
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique,
                           parse_constant=_reject_constant)
        if type(value) is not dict:
            raise ValueError("expected object")
        # Reject nonfinite values (e.g. 1e999) and invalid Unicode.
        canonical(value)
        return value
    except (ValueError, RecursionError, UnicodeError, OverflowError) as exc:
        raise ValueError("invalid receipt JSON") from exc


def _pin(value):
    if type(value) is not str or not SHA.fullmatch(value):
        raise ValueError("invalid trusted digest")
    return value


def _id(value):
    if type(value) is not str or not ID.fullmatch(value):
        raise ValueError("invalid trusted identifier")
    return value


def _part(value):
    if type(value) is not str or len(value) > MAX_DIGITS or not re.fullmatch(
            r"0|[1-9][0-9]*", value):
        raise ValueError("invalid exact fraction part")
    return int(value)


def _inputs(cards, riffles):
    if type(cards) is not int or not 1 <= cards <= 104:
        raise ValueError("invalid cards")
    if type(riffles) is not int or not 0 <= riffles <= 20:
        raise ValueError("invalid riffles")


def bind_observation(*, evaluation_record_bytes, result_file_bytes, registration):
    """Bind exact values to externally supplied trusted pins.

    Caller must derive registration from a separately verified ledger, frozen
    study and independently retained artifact hashes, not the candidate.
    This function does not verify a ledger chain, source, runtime, or signature.
    """
    required = {"run_id", "observation_id", "evaluation", "engine_seed",
                "cards", "riffles", "evaluator_sha256", "evaluation_sha256",
                "result_sha256", "candidate_tree_sha256", "ledger_head_sha256"}
    if type(registration) is not dict or set(registration) != required:
        raise ValueError("invalid registration fields")
    reg = registration
    _id(reg["run_id"])
    _id(reg["observation_id"])
    for key in required:
        if key.endswith("_sha256"):
            _pin(reg[key])
    _inputs(reg["cards"], reg["riffles"])
    if type(reg["evaluation"]) is not int or reg["evaluation"] < 0:
        raise ValueError("invalid evaluation ordinal")
    if type(reg["engine_seed"]) is not int:
        raise ValueError("invalid E01 administrative seed")
    rec = _parse(evaluation_record_bytes)
    result = _parse(result_file_bytes)
    if digest(canonical(rec)) != reg["evaluation_sha256"]:
        raise ValueError("evaluation record pin mismatch")
    if digest(result_file_bytes) != reg["result_sha256"]:
        raise ValueError("result file pin mismatch")
    if (rec.get("status") != "ok" or type(rec.get("returncode")) is not int
            or rec["returncode"] != 0 or rec.get("timed_out") is not False
            or rec.get("cancelled", False) is not False or rec.get("error")):
        raise ValueError("evaluation not successful")
    for name in ("evaluator_hash_before", "evaluator_hash_after"):
        if rec.get(name) != reg["evaluator_sha256"]:
            raise ValueError("evaluator pin mismatch")
    for key, expected in (("seed", reg["engine_seed"]),
                          ("evaluation", reg["evaluation"])):
        if type(rec.get(key)) is not int or rec[key] != expected:
            raise ValueError("evaluation identity mismatch")
    metrics = result.get("metrics")
    if type(metrics) is not dict or set(metrics) != METRIC_FIELDS:
        raise ValueError("invalid R02 metrics")
    if canonical(metrics) != canonical(rec.get("metrics")):
        raise ValueError("ledger metrics differ from result file")
    _inputs(metrics["cards"], metrics["riffles"])
    if (metrics["cards"], metrics["riffles"]) != (reg["cards"], reg["riffles"]):
        raise ValueError("registered inputs differ")
    if metrics["exact_match"] is not True:
        raise ValueError("oracle exact-match gate not met")
    n, d = _part(metrics["numerator"]), _part(metrics["denominator"])
    if d == 0 or not 0 <= n <= d or math.gcd(n, d) != 1:
        raise ValueError("invalid reduced exact distance")
    return {
        "schema": "athena.research-exact-observation-proposal/1",
        "id": reg["observation_id"], "run_id": reg["run_id"],
        "metric": "total_variation_distance", "unit": "dimensionless",
        "value": {"numerator": str(n), "denominator": str(d)},
        "sampling": {"kind": "deterministic", "scientific_seed": None,
                     "e01_administrative_seed": reg["engine_seed"]},
        "inputs": {"cards": reg["cards"], "riffles": reg["riffles"]},
        "evidence": {key: reg[key] for key in (
            "evaluation", "evaluator_sha256", "evaluation_sha256",
            "result_sha256", "candidate_tree_sha256", "ledger_head_sha256")},
        "status": "review_required",
        "limitations": "Pin consistency only; independent ledger, provenance, oracle custody and scientific review required.",
    }
