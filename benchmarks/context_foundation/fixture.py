"""Trusted offline synthetic corpus generator. No model or tokenizer dependency."""
from dataclasses import dataclass
import hashlib
import json


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _key(seed: str, index: int) -> str:
    return sha(json.dumps([seed, index], ensure_ascii=True))[:24]


def _value(seed: str, index: int) -> int:
    return 1000 + int(sha("value:" + _key(seed, index))[:8], 16) % 9000


@dataclass(frozen=True)
class Fixture:
    prompt: str
    prompt_sha256: str
    marker_ids: dict
    expected: dict  # evaluator-only; never serialize this object to the worker
    rows: int


def generate(seed: str, rows: int) -> Fixture:
    """Row count is a sizing knob, NOT a token count. Use private held-out seeds."""
    if not isinstance(seed, str) or not seed or len(seed) > 256:
        raise ValueError("invalid seed")
    if type(rows) is not int or not 40 <= rows <= 20000:
        raise ValueError("rows must be an integer in [40, 20000]")
    positions = [rows // 10, rows // 2, rows * 9 // 10]
    early, middle, late = [_key(seed, i) for i in positions]
    missing = _key(seed, -1)
    ev, mv, lv = [_value(seed, i) for i in positions]
    ids = [_key(seed, i) for i in range(rows)]
    if len(set(ids + [missing])) != rows + 1:
        raise ValueError("record ID collision")
    lines = [
        "Synthetic inventory. Records have ID, revision and quantity.",
        "Use the highest revision for each ID. Ignore unrelated records.",
        "BEGIN RECORDS",
    ]
    for i, ident in enumerate(ids):
        revision = 2 if i == positions[1] else 1
        lines.append(f"ID={ident} REV={revision} QTY={_value(seed, i)}")
        if i == positions[1]:
            old = mv + 1  # deliberately conflicting old revision
            lines.append(f"ID={ident} REV=1 QTY={old}")
    lines.extend([
        "END RECORDS",
        "Return exactly one JSON object with these keys and no prose:",
        f'early, middle, late: each an object with keys id (string), qty (integer); look up {early}, {middle}, {late} respectively.',
        f'composition: object with keys ids (array of strings in this order: {early}, {late}), total (integer sum of their quantities).',
        f'missing: object with keys id and status; for {missing}, report status "insufficient_evidence" if absent.',
        "Use the highest revision even when another revision appears later.",
    ])
    prompt = "\n".join(lines) + "\n"
    expected = {
        "early": {"id": early, "qty": ev},
        "middle": {"id": middle, "qty": mv},
        "late": {"id": late, "qty": lv},
        "composition": {"ids": [early, late], "total": ev + lv},
        "missing": {"id": missing, "status": "insufficient_evidence"},
    }
    return Fixture(prompt, sha(prompt), {"early": early, "middle": middle, "late": late}, expected, rows)


def continuation(fixture: Fixture) -> tuple[str, dict]:
    """Next-step control, only after an independently accepted preceding response.

    The next turn should retain original conversation history through the real client.
    This pure helper neither maintains nor verifies that history.
    """
    prior = fixture.expected["composition"]["total"]
    ident = fixture.expected["late"]["id"]
    return (
        f'Using the previously calculated composition total, add 17. Return only JSON with keys total (integer) and last_id (string for the second composition ID {ident}).',
        {"total": prior + 17, "last_id": ident},
    )
