"""Proposed EXP-04 packet contract; read-only, not a live calibration gate.

The trusted reviewer supplies the preregistered plan digest and captured receipt
digest. Structural consistency is not proof of capture provenance.
"""
import hashlib
import json
import math
import re
from scripts import expert_cache_sim as sim

MAX_JSON = 65536
MAX_TRACE = 8 * 1024 * 1024
HEX = re.compile(r"[0-9a-f]{64}")
POLICIES = {"lru", "lfu", "lfu-decay", "per-layer-lru", "static+lru"}
PLAN = {"schema", "run_id", "model", "engine_sha256", "config_sha256",
        "capture_tool_sha256", "measurement_source", "engine_policy", "budget_gib",
        "warmup_tokens", "pin_fraction", "half_life", "drive_gbps", "compute_ms_per_token"}
RECEIPT = {"kind", "plan_sha256", "run_id", "model", "engine_sha256", "config_sha256",
           "capture_tool_sha256", "measurement_source", "engine_policy", "budget_gib",
           "trace_sha256", "profile_sha256", "phase", "drafting", "warmup_tokens",
           "decode_first", "decode_last", "decode_tokens", "expert_accesses", "expert_hits",
           "elapsed_ms", "decode_hit_rate", "decode_ms_per_token"}

def _sha(raw):
    return hashlib.sha256(raw).hexdigest()

def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k] = v
    return result

def _constant(_):
    raise ValueError("nonfinite JSON constant")

def _json(raw, pin, fields):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_JSON or _sha(raw) != pin:
        raise ValueError("invalid JSON snapshot or external pin")
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_constant)
    if not isinstance(obj, dict) or set(obj) != fields:
        raise ValueError("unexpected packet fields")
    return obj

def _num(v, lo=0, hi=math.inf):
    return type(v) in (int, float) and math.isfinite(v) and lo <= v <= hi

def _text(v):
    return isinstance(v, str) and 0 < len(v) <= 200 and bool(v.strip())

def _trace(raw, pin, model):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_TRACE or _sha(raw) != pin:
        raise ValueError("trace snapshot or pin mismatch")
    trace = sim.parse_trace(raw.decode("utf-8").splitlines())
    if (trace.header.get("synthetic") is not False
            or trace.header.get("source") != "strata-route-dump"
            or trace.header.get("model") != model
            or any(row[3] == "verify" for row in trace.rows)
            or not sim._complete_decode(trace)):
        raise ValueError("incomplete or nonmatching declared undrafted decode trace")
    return trace

def review_packet(plan_raw, plan_pin, receipt_raw, receipt_pin, trace_raw, profile_raw=None):
    p = _json(plan_raw, plan_pin, PLAN)
    r = _json(receipt_raw, receipt_pin, RECEIPT)
    if p["schema"] != "athena.exp04.plan/1" or r["kind"] != "strata-decode-measurement":
        raise ValueError("packet schema mismatch")
    if not all(_text(p[k]) for k in ("run_id", "model", "measurement_source")):
        raise ValueError("missing declared capture identity")
    if not all(isinstance(p[k], str) and HEX.fullmatch(p[k]) for k in
               ("engine_sha256", "config_sha256", "capture_tool_sha256")):
        raise ValueError("invalid capture pins")
    if not isinstance(p["engine_policy"], str) or p["engine_policy"] not in POLICIES:
        raise ValueError("non-demand or unsupported policy")
    if not (_num(p["budget_gib"]) and p["budget_gib"] > 0
            and _num(p["pin_fraction"], 0, 1) and _num(p["half_life"]) and p["half_life"] > 0
            and _num(p["drive_gbps"]) and p["drive_gbps"] > 0
            and _num(p["compute_ms_per_token"])):
        raise ValueError("invalid preregistered replay assumptions")
    if type(p["warmup_tokens"]) is not int or p["warmup_tokens"] < 0:
        raise ValueError("invalid absolute warmup cutoff")
    matched = ("run_id", "model", "engine_sha256", "config_sha256", "capture_tool_sha256",
               "measurement_source", "engine_policy", "budget_gib", "warmup_tokens")
    if r["plan_sha256"] != plan_pin or any(type(r[k]) is not type(p[k]) or r[k] != p[k] for k in matched):
        raise ValueError("capture plan mismatch")
    if r["phase"] != "decode" or r["drafting"] is not False:
        raise ValueError("only undrafted decode supported")
    trace = _trace(trace_raw, r["trace_sha256"], p["model"])
    if p["engine_policy"] == "static+lru":
        profile = _trace(profile_raw, r["profile_sha256"], p["model"])
        if not sim._same_geometry(trace, profile) or trace.rows == profile.rows:
            raise ValueError("separate matching profile required")
    elif profile_raw is not None or r["profile_sha256"] is not None:
        raise ValueError("unexpected profile for nonstatic policy")
    tokens = sorted({t for t, _, _, phase in trace.rows
                     if phase == "decode" and t >= p["warmup_tokens"]})
    if not tokens or any(type(r[k]) is not int for k in
                         ("decode_first", "decode_last", "decode_tokens", "expert_accesses", "expert_hits")):
        raise ValueError("invalid measured decode window")
    accesses = len(tokens) * trace.layers * trace.header["topk"]
    if (r["decode_first"], r["decode_last"], r["decode_tokens"], r["expert_accesses"]) != (
            tokens[0], tokens[-1], len(tokens), accesses):
        raise ValueError("measurement interval or access denominator mismatch")
    if not 0 <= r["expert_hits"] <= accesses or not _num(r["elapsed_ms"]) or r["elapsed_ms"] <= 0:
        raise ValueError("invalid raw measurement counters")
    hit = r["expert_hits"] / accesses
    ms = r["elapsed_ms"] / len(tokens)
    if not (_num(r["decode_hit_rate"], 0, 1) and _num(r["decode_ms_per_token"])
            and math.isclose(r["decode_hit_rate"], hit, rel_tol=1e-9, abs_tol=1e-12)
            and math.isclose(r["decode_ms_per_token"], ms, rel_tol=1e-9, abs_tol=1e-12)):
        raise ValueError("derived metric mismatch")
    return {"status": "declared_packet_bound_review_required", "plan_sha256": plan_pin,
            "receipt_sha256": receipt_pin, "trace_sha256": r["trace_sha256"],
            "profile_sha256": r["profile_sha256"], "decode_tokens": len(tokens),
            "decode_hit_rate": hit, "decode_ms_per_token": ms,
            "use_for_decisions": False, "calibrated": False,
            "unresolved": ["capture-tool provenance and execution", "raw counter semantics",
                           "independent pin custody", "replay and numerical tolerance review"]}
