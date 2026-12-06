"""Fabricated packet controls only; no measured Strata routing or execution."""
import hashlib
import json
import unittest
from scripts import expert_cache_sim as sim
from calibration_packet import review_packet

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def encode(obj):
    return json.dumps(obj, sort_keys=True).encode("utf-8")

def trace(seed=1, synthetic=False, model="stub-model", **kw):
    # Fabricated declared measurement-shaped fixture, never live evidence.
    t = sim.synth_trace(layers=2, experts=16, topk=3, tokens=8,
                        expert_bytes=[10, 20], seed=seed, model=model, **kw)
    t.header.update(synthetic=synthetic, source="strata-route-dump")
    return sim.dump_trace(t).encode("utf-8")

def fixture(policy="static+lru"):
    raw = trace()
    profile = trace(seed=3) if policy == "static+lru" else None
    p = {"schema": "athena.exp04.plan/1", "run_id": "stub", "model": "stub-model",
         "engine_sha256": "a"*64, "config_sha256": "b"*64, "capture_tool_sha256": "c"*64,
         "measurement_source": "fabricated-counter-fixture", "engine_policy": policy,
         "budget_gib": 8, "warmup_tokens": 2, "pin_fraction": .75,
         "half_life": 64, "drive_gbps": 3.2, "compute_ms_per_token": 100}
    r = {k: p[k] for k in ("run_id", "model", "engine_sha256", "config_sha256",
                           "capture_tool_sha256", "measurement_source", "engine_policy",
                           "budget_gib", "warmup_tokens")}
    r.update(kind="strata-decode-measurement", plan_sha256=sha(encode(p)),
             trace_sha256=sha(raw), profile_sha256=sha(profile) if profile else None,
             phase="decode", drafting=False, decode_first=2, decode_last=7,
             decode_tokens=6, expert_accesses=36, expert_hits=18, elapsed_ms=600,
             decode_hit_rate=.5, decode_ms_per_token=100)
    return p, r, raw, profile

def invoke(p, r, raw, profile):
    pb, rb = encode(p), encode(r)
    return review_packet(pb, sha(pb), rb, sha(rb), raw, profile)

class TestCalibrationPacket(unittest.TestCase):
    def test_bound_packet_never_calibrates(self):
        result = invoke(*fixture())
        self.assertEqual(result["decode_tokens"], 6)
        self.assertEqual(result["decode_hit_rate"], .5)
        self.assertEqual(result["decode_ms_per_token"], 100)
        self.assertFalse(result["use_for_decisions"])
        self.assertFalse(result["calibrated"])

    def test_nonstatic_no_profile(self):
        self.assertFalse(invoke(*fixture("lru"))["calibrated"])

    def test_external_pins_and_byte_replacement(self):
        p, r, raw, profile = fixture()
        pb, rb = encode(p), encode(r)
        with self.assertRaises(ValueError):
            review_packet(pb, "0"*64, rb, sha(rb), raw, profile)
        with self.assertRaises(ValueError):
            review_packet(pb, sha(pb), rb, "0"*64, raw, profile)
        with self.assertRaises(ValueError):
            invoke(p, r, raw+b"\n", profile)
        with self.assertRaises(ValueError):
            invoke(p, r, raw, profile+b"\n")

    def test_capture_identity_and_plan_mismatch(self):
        for k, v in (("engine_sha256", "d"*64), ("warmup_tokens", 3),
                     ("budget_gib", True), ("capture_tool_sha256", "d"*64),
                     ("measurement_source", "other")):
            p, r, raw, profile = fixture()
            r[k] = v
            with self.subTest(k=k), self.assertRaises(ValueError):
                invoke(p, r, raw, profile)

    def test_bad_window_and_counters(self):
        for k, v in (("decode_first", 1), ("decode_last", 6), ("decode_tokens", 7),
                     ("expert_accesses", 35), ("expert_hits", 37), ("elapsed_ms", 0),
                     ("decode_hit_rate", .6), ("decode_ms_per_token", 99),
                     ("drafting", True), ("expert_hits", True)):
            p, r, raw, profile = fixture()
            r[k] = v
            with self.subTest(k=k), self.assertRaises(ValueError):
                invoke(p, r, raw, profile)

    def test_bad_trace_label_and_incomplete_rows(self):
        for raw in (trace(synthetic=True), trace(model="other"),
                    b"\n".join(trace().splitlines()[:-1])+b"\n"):
            p, r, _, profile = fixture()
            r["trace_sha256"] = sha(raw)
            with self.assertRaises(ValueError):
                invoke(p, r, raw, profile)

    def test_profile_must_be_separate_and_matching(self):
        p, r, raw, _ = fixture()
        r["profile_sha256"] = sha(raw)
        with self.assertRaises(ValueError):
            invoke(p, r, raw, raw)
        other = trace(seed=3, model="other")
        r["profile_sha256"] = sha(other)
        with self.assertRaises(ValueError):
            invoke(p, r, raw, other)
        p, r, raw, _ = fixture("lru")
        r["profile_sha256"] = sha(other)
        with self.assertRaises(ValueError):
            invoke(p, r, raw, other)

    def test_prefill_warmup_is_absolute_index(self):
        p, r, _, profile = fixture()
        raw = trace(prefill_tokens=3)
        r.update(trace_sha256=sha(raw), decode_first=3, decode_last=7,
                 decode_tokens=5, expert_accesses=30, expert_hits=15,
                 elapsed_ms=500)
        self.assertEqual(invoke(p, r, raw, profile)["decode_tokens"], 5)

if __name__ == "__main__":
    unittest.main()
