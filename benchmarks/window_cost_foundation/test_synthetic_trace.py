"""Actual cache simulator synthetic format; no inference or measured trace."""
import hashlib
import json
import unittest

from scripts import expert_cache_sim as sim
from synthetic_trace import compare, parse_request

def fixture(**changes):
    options = dict(layers=3, experts=16, topk=3, tokens=9,
                   expert_bytes=[10, 20, 30], seed=5)
    options.update(changes)
    return sim.dump_trace(sim.synth_trace(**options)).encode("utf-8")

def edit(raw, action):
    rows = [json.loads(line) for line in raw.splitlines()]
    action(rows)
    return ("\n".join(json.dumps(row) for row in rows) + "\n").encode()

class TestSyntheticTrace(unittest.TestCase):
    def test_actual_generator_and_byte_pins(self):
        raw = fixture()
        out = compare((raw,), (1, 2, 4, 8))
        self.assertEqual(out["request_sha256"], [hashlib.sha256(raw).hexdigest()])
        self.assertEqual(out["evidence"], "synthetic_union_method_only")
        self.assertEqual(out["request_positions"], [9])
        self.assertEqual(out["widths"][0]["unshared_expert_bytes"], 1620)
        self.assertEqual(out["widths"][0]["within_window_reuse_fraction"], 0)
        self.assertTrue(all(w["positions"] == 9 for w in out["widths"]))
        self.assertTrue(all(w["within_window_union_bytes"] <= 1620 for w in out["widths"]))

    def test_requests_do_not_cross_boundary(self):
        raw = fixture(tokens=5)
        out = compare((raw, raw), (4,))
        self.assertEqual(out["widths"][0]["windows"], 4)
        self.assertEqual(out["widths"][0]["positions"], 10)

    def test_mixed_geometry_refused(self):
        with self.assertRaises(ValueError):
            compare((fixture(), fixture(expert_bytes=10)), (1,))

    def test_prefill_and_verify_refused(self):
        with self.assertRaises(ValueError):
            parse_request(fixture(prefill_tokens=2))
        with self.assertRaises(ValueError):
            parse_request(edit(fixture(), lambda rows: rows[1].update(p="verify")))

    def test_nonsynthetic_or_other_source_refused(self):
        for patch in ({"synthetic": False}, {"source": "strata-route-dump"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                parse_request(edit(fixture(), lambda rows: rows[0].update(patch)))

    def test_duplicate_layer_partial_or_gap_refused(self):
        for action in (lambda rows: rows[2].update(l=0),
                       lambda rows: rows.pop(),
                       lambda rows: rows[1].update(e=[1]),
                       lambda rows: [row.update(t=row["t"]+1) for row in rows[1:]]):
            with self.subTest(action=action), self.assertRaises(ValueError):
                parse_request(edit(fixture(), action))

    def test_width_and_input_bounds(self):
        raw = fixture()
        for widths in ((), (0,), (65,), (2, 1), (1, 1), (True,)):
            with self.subTest(widths=widths), self.assertRaises(ValueError):
                compare((raw,), widths)
        with self.assertRaises(ValueError):
            compare((raw,) * 33, (1,))

    def test_nested_widths_nonincreasing_for_divisible_request(self):
        raw = fixture(tokens=16)
        rows = compare((raw,), (1, 2, 4, 8, 16))["widths"]
        union = [r["within_window_union_bytes"] for r in rows]
        self.assertEqual(union, sorted(union, reverse=True))

if __name__ == "__main__":
    unittest.main()
