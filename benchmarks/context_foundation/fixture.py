"""Offline synthetic context fixtures. No runtime, tokenizer or engine dependency."""
from dataclasses import dataclass
import hashlib
import json
import re

VERSION = "athena-context-fixture-v1"
MAX_RECORDS = 20000
CASES = ("early", "middle", "late", "compose", "distractor", "missing", "continuation")


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def derive(seed, label):
    return digest(f"{VERSION}:{seed}:{label}")


@dataclass(frozen=True)
class Fixture:
    manifest: dict
    prompt: str
    private_expected: dict


def generate(seed: int, records: int = 300, case: str = "early") -> Fixture:
    """Positions are record/character offsets, never token counts."""
    if type(seed) is not int or not 0 <= seed < 2**64:
        raise ValueError("seed must be unsigned 64-bit integer")
    if type(records) is not int or not 30 <= records <= MAX_RECORDS:
        raise ValueError("record count outside fixture bounds")
    if case not in CASES:
        raise ValueError("unknown case")
    keys = {name: "K" + derive(seed, name)[:16] for name in
            ("early", "middle", "late", "missing", "prior")}
    if len(set(keys.values())) != len(keys):
        raise ValueError("key collision")
    values = {name: int(derive(seed, "value-" + name)[:8], 16) % 90000 + 10000
              for name in ("early", "middle", "late")}
    locations = {"early": records // 10, "middle": records // 2,
                 "late": records * 9 // 10}
    rows = []
    for i in range(records):
        h = derive(seed, f"filler-{i}")
        rows.append(f"F{i:06d} | archive | {h[:24]} | "
                    f"routine inventory note {h[24:48]}\n")
    for name, index in locations.items():
        rows[index] = f"{keys[name]} | version=2 | value={values[name]}\n"
    old = locations["middle"] + 1
    rows[old] = f"{keys['middle']} | version=1 | value={values['middle'] + 1}\n"
    header = ("Use only the records below. Version 2 supersedes version 1. "
              "Return exactly one JSON object, no markdown or commentary.\n"
              "BEGIN RECORDS\n")
    prior = ""
    if case in ("early", "middle", "late", "distractor"):
        name = "middle" if case == "distractor" else case
        question = f"Retrieve current value for {keys[name]}; return key, version, value."
        expected = {"key": keys[name], "version": 2, "value": values[name]}
    elif case == "compose":
        names = ("early", "late")
        question = ("Add current values for " + " and ".join(keys[n] for n in names)
                    + "; return keys in that order, values in that order, sum.")
        expected = {"keys": [keys[n] for n in names],
                    "values": [values[n] for n in names],
                    "sum": sum(values[n] for n in names)}
    elif case == "missing":
        question = (f"Retrieve current value for {keys['missing']}. "
                    "If absent, return status=insufficient_evidence and key only.")
        expected = {"status": "insufficient_evidence", "key": keys["missing"]}
    else:
        previous = int(derive(seed, "prior-state")[:8], 16) % 10000
        prior = f"Prior accepted state: key={keys['prior']}, balance={previous}.\n"
        question = (f"Add the current value for {keys['late']} to that balance. "
                    "Return prior_key, source_key, prior_balance, new_balance.")
        expected = {"prior_key": keys["prior"], "source_key": keys["late"],
                    "prior_balance": previous, "new_balance": previous + values["late"]}
    body = "".join(rows)
    prompt = header + body + "END RECORDS\n" + prior + question + "\n"
    offsets = {}
    for name, index in locations.items():
        start = len(header) + sum(map(len, rows[:index]))
        offsets[name] = {"record_index": index, "char_start": start,
                         "char_end": start + len(rows[index])}
    manifest = {"version": VERSION, "case": case, "records": records,
                "task_id": derive(seed, f"{records}:{case}")[:24],
                "prompt_sha256": digest(prompt), "characters": len(prompt),
                "positions": offsets, "token_count": None,
                "token_position_status": "unmeasured"}
    return Fixture(manifest, prompt, expected)


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _equal(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            _equal(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(
            _equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def score(fixture: Fixture, response: str) -> dict:
    """Trusted caller supplies private fixture. Never expose expected values."""
    if not isinstance(response, str) or len(response) > 16384:
        return {"passed": False, "reason": "invalid_response_size", "fields": {}}
    try:
        parsed = json.loads(response, object_pairs_hook=_object)
    except (ValueError, RecursionError):
        return {"passed": False, "reason": "invalid_json", "fields": {}}
    expected = fixture.private_expected
    if type(parsed) is not dict or parsed.keys() != expected.keys():
        return {"passed": False, "reason": "field_set_mismatch", "fields": {}}
    fields = {k: _equal(parsed[k], v) for k, v in expected.items()}
    passed = all(fields.values())
    return {"passed": passed, "reason": "pass" if passed else "wrong_value",
            "fields": fields}


def assess_occupancy(*, target: int, measured_input: int | None,
                     context_limit: int, reserve: int, truncated: bool | None,
                     tolerance_ppm: int = 10000) -> str:
    """Classify declared backend evidence; does not authenticate instrumentation."""
    if any(type(v) is not int for v in (target, context_limit, reserve, tolerance_ppm)):
        raise ValueError("integer counts required")
    if target <= 0 or context_limit <= 0 or reserve <= 0 or not 0 <= tolerance_ppm <= 100000:
        raise ValueError("invalid occupancy constraints")
    if measured_input is not None and (type(measured_input) is not int or measured_input <= 0):
        raise ValueError("invalid measured count")
    if truncated is not None and type(truncated) is not bool:
        raise ValueError("invalid truncation state")
    if target + reserve > context_limit:
        return "not_admissible"
    if measured_input is None or truncated is None:
        return "unverified"
    if truncated:
        return "truncated"
    if measured_input + reserve > context_limit:
        return "not_admissible"
    if abs(measured_input - target) * 1000000 > target * tolerance_ppm:
        return "outside_tolerance"
    return "within_tolerance"
