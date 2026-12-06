"""Consolidated evaluator-side declared evidence gates; never launches an engine."""
import re
from fixture import Fixture, digest, score

_HEX = re.compile(r"[0-9a-f]{64}")
_BANDS = {"early": (5, 15), "middle": (45, 55), "late": (85, 95)}
_PINS = ("prompt_sha256", "serialized_sha256", "tokenizer_sha256",
         "template_sha256", "route_config_sha256", "evaluator_sha256")


def _hash(value):
    return isinstance(value, str) and _HEX.fullmatch(value) is not None


def verify_occupancy(fixture: Fixture, frozen: dict, receipt: dict) -> dict:
    """Check consistency of declared, independently obtained evidence.

    Not authentication, actual token measurement, safety or acceptance. The
    caller owns instrumentation, exact request identity and the trust boundary.
    Marker offsets must be measured in the full serialized model token stream,
    at the first token intersecting the anchored record row. Markerless second
    turns are scored separately; they cannot pass this occupancy gate.
    """
    reasons = []
    if not isinstance(frozen, dict) or not isinstance(receipt, dict):
        return {"declared_evidence_pass": False, "reasons": ["malformed_records"]}
    for key in _PINS:
        pin = frozen.get(key)
        if not _hash(pin) or receipt.get(key) != pin:
            reasons.append("pin:" + key)
    if (frozen.get("prompt_sha256") != digest(fixture.prompt)
            or fixture.manifest.get("prompt_sha256") != digest(fixture.prompt)):
        reasons.append("fixture_prompt_mismatch")
    if (frozen.get("task_id") != fixture.manifest.get("task_id")
            or not isinstance(frozen.get("task_id"), str)
            or not frozen["task_id"] or receipt.get("task_id") != frozen["task_id"]):
        reasons.append("task_id")
    if (frozen.get("count_semantics") != "full_serialized_input/v1"
            or receipt.get("count_semantics") != frozen.get("count_semantics")):
        reasons.append("count_semantics")
    target, planned, limit, reserve = (frozen.get(k) for k in (
        "target", "planned_tokens", "context_limit", "output_reserve"))
    actual = receipt.get("backend_input_tokens")
    tolerance = frozen.get("tolerance_ppm")
    if type(tolerance) is not int or not 0 <= tolerance <= 100000:
        reasons.append("invalid_tolerance")
    elif all(type(n) is int and n > 0 for n in (target, planned, actual, limit, reserve)):
        if target not in (4096, 16384, 32768, 65536):
            reasons.append("unsupported_target")
        if any(abs(n - target) * 1000000 > target * tolerance for n in (planned, actual)):
            reasons.append("outside_tolerance")
        if actual != planned:
            reasons.append("backend_tokenizer_count_mismatch")
        if max(actual, planned, target) + reserve > limit:
            reasons.append("insufficient_output_reserve")
    else:
        reasons.append("invalid_counts")
    for key in ("context_limit", "output_reserve"):
        if type(receipt.get(key)) is not int or receipt.get(key) != frozen.get(key):
            reasons.append("effective:" + key)
    if receipt.get("source") != "backend_reported" or receipt.get("truncated") is not False:
        reasons.append("missing_backend_count_or_truncation_evidence")
    if receipt.get("admitted") is not True:
        reasons.append("not_admitted")
    anchors = fixture.manifest.get("positions")
    if (not isinstance(anchors, dict) or anchors.keys() != _BANDS.keys()
            or any(not isinstance(a, dict) or type(a.get("char_start")) is not int
                   or type(a.get("char_end")) is not int
                   or not 0 <= a["char_start"] < a["char_end"] <= len(fixture.prompt)
                   or type(a.get("record_index")) is not int or a["record_index"] < 0
                   for a in anchors.values())):
        reasons.append("missing_or_invalid_fixture_anchors")
    elif not (anchors["early"]["char_end"] <= anchors["middle"]["char_start"]
              and anchors["middle"]["char_end"] <= anchors["late"]["char_start"]):
        reasons.append("unordered_fixture_anchors")
    offsets, observed = frozen.get("marker_offsets"), receipt.get("marker_offsets")
    if (not isinstance(offsets, dict) or not isinstance(observed, dict)
            or offsets.keys() != _BANDS.keys() or observed.keys() != _BANDS.keys()):
        reasons.append("missing_marker_offsets")
    else:
        for name, (low, high) in _BANDS.items():
            offset = offsets[name]
            if type(offset) is not int or type(observed[name]) is not int or observed[name] != offset:
                reasons.append("marker_mismatch:" + name)
            elif type(planned) is not int or planned <= 0 or not low * planned <= 100 * offset <= high * planned:
                reasons.append("marker_band:" + name)
    return {"declared_evidence_pass": not reasons, "reasons": reasons}


def prepare_next_turn(first: Fixture, first_response: str) -> Fixture:
    """Prepare a true second-turn question after an independently scored compose turn.

    Keep first prompt and exact accepted response in actual client history.
    The returned private manifest binds both; it does not verify retained history.
    """
    if first.manifest.get("case") != "compose" or not score(first, first_response)["passed"]:
        raise ValueError("independently correct compose turn required")
    if first.manifest.get("prompt_sha256") != digest(first.prompt):
        raise ValueError("first prompt digest mismatch")
    prompt = ("Using your immediately preceding composition result, add 17 to its sum. "
              "Return exactly one JSON object with keys total (integer) and last_key "
              "(the second key in your preceding composition result).")
    manifest = {
        "version": "athena-context-next-turn-v1",
        "case": "next_turn",
        "task_id": digest(first.manifest["task_id"] + ":" + digest(first_response))[:24],
        "prompt_sha256": digest(prompt),
        "prior_prompt_sha256": digest(first.prompt),
        "prior_response_sha256": digest(first_response),
        "prior_task_id": first.manifest["task_id"],
        "history_status": "unverified",
    }
    return Fixture(manifest, prompt, {
        "total": first.private_expected["sum"] + 17,
        "last_key": first.private_expected["keys"][1],
    })
