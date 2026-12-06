"""Strict independent scoring helpers; no candidate execution."""
import hashlib
import json
import re

_HEX = re.compile(r"[0-9a-f]{64}")
_BANDS = {"early": (5, 15), "middle": (45, 55), "late": (85, 95)}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("nonfinite JSON constant: " + value)


def _equal(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(_equal(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(_equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def score(response: str, expected: dict) -> dict:
    """Return separate verdicts; no expected values in the public result."""
    failed = {key: False for key in expected}
    if not isinstance(response, str) or len(response) > 32768:
        return {"valid_shape": False, "cases": failed, "all_pass": False}
    try:
        data = json.loads(response, object_pairs_hook=_unique, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        return {"valid_shape": False, "cases": failed, "all_pass": False}
    if type(data) is not dict or data.keys() != expected.keys():
        return {"valid_shape": False, "cases": failed, "all_pass": False}
    cases = {key: _equal(data[key], value) for key, value in expected.items()}
    return {"valid_shape": True, "cases": cases, "all_pass": bool(cases) and all(cases.values())}


def occupancy(frozen: dict, receipt: dict) -> dict:
    """Check declared adapter evidence, not authenticate it or measure a backend.

    Both dictionaries must originate from trusted evaluator-side code.
    Unknown, malformed or inconsistent evidence cannot pass this gate.
    Token offsets refer to the selected highest-revision record in the FULL
    serialized model input, not prefix retokenization or document characters.
    """
    reasons = []
    required = ("prompt_sha256", "serialized_sha256", "tokenizer_sha256", "template_sha256")
    for key in required:
        pin = frozen.get(key)
        if not isinstance(pin, str) or not _HEX.fullmatch(pin) or receipt.get(key) != pin:
            reasons.append("pin:" + key)
    if frozen.get("count_semantics") != "full_serialized_input/v1" or receipt.get("count_semantics") != frozen.get("count_semantics"):
        reasons.append("count_semantics")
    target = frozen.get("target")
    planned = frozen.get("planned_tokens")
    actual = receipt.get("backend_input_tokens")
    limit = frozen.get("context_limit")
    reserve = frozen.get("output_reserve")
    if not all(type(n) is int and n > 0 for n in (target, planned, actual, limit, reserve)):
        reasons.append("invalid_counts")
    else:
        if target not in (4096, 16384, 32768, 65536):
            reasons.append("unsupported_target")
        if abs(planned - target) * 100 > target or abs(actual - target) * 100 > target:
            reasons.append("outside_proposed_1pct_tolerance")
        if actual != planned:
            reasons.append("backend_tokenizer_count_mismatch")
        if max(actual, planned) + reserve > limit:
            reasons.append("insufficient_output_reserve")
    if receipt.get("source") != "backend_reported" or receipt.get("truncated") is not False:
        reasons.append("missing_backend_count_or_truncation_evidence")
    if receipt.get("admitted") is not True:
        reasons.append("not_admitted")
    offsets = frozen.get("marker_offsets")
    if not isinstance(offsets, dict) or offsets.keys() != _BANDS.keys() or receipt.get("marker_offsets") != offsets:
        reasons.append("missing_or_changed_marker_offsets")
    elif type(planned) is int and planned > 0:
        for key, (low, high) in _BANDS.items():
            offset = offsets[key]
            if type(offset) is not int or not low * planned <= 100 * offset <= high * planned:
                reasons.append("marker_band:" + key)
    return {"declared_evidence_pass": not reasons, "reasons": reasons}
