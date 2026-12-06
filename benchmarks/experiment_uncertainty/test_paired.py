import unittest
from fractions import Fraction
from paired import analyze

def record(deltas):
    seeds = list(range(101, 101 + len(deltas)))
    def row(seed, value):
        return {"seed": seed, "status": "ok", "gates_passed": True,
                "metrics": {"sim_ms": value, "rhs_evals": value}}
    return {"kind": "reproduction", "passed": True,
            "baseline_repeats": [row(s, 100 + d) for s, d in zip(seeds, deltas)],
            "repeats": [row(s, 100) for s in reversed(seeds)]}, seeds

class TestPaired(unittest.TestCase):
    def test_pair_by_seed_not_position(self):
        r, s = record([3, 8, -2])
        out = analyze(r, s, "sim_ms")
        self.assertEqual([p["baseline_minus_candidate"] for p in out["pairs"]], [3, 8, -2])
        self.assertEqual(out["median_difference"], 3)
        self.assertEqual(out["status"], "descriptive_only_design_unverified")

    def test_three_insufficient(self):
        r, s = record([1, 2, 3])
        out = analyze(r, s, "sim_ms", iid_seed_design=True)
        self.assertIsNone(out["interval"])
        self.assertEqual(out["max_finite_coverage"], .75)
        self.assertEqual(out["status"], "insufficient_independent_pairs")

    def test_six_finite(self):
        r, s = record([1, 2, 3, 4, 5, 6])
        out = analyze(r, s, "sim_ms", iid_seed_design=True)
        self.assertEqual(out["interval"], {"lower": 1, "upper": 6, "guaranteed_coverage": .96875})

    def test_tighter_interval(self):
        r, s = record(list(range(10)))
        out = analyze(r, s, "sim_ms", iid_seed_design=True, confidence=Fraction(9, 10))
        self.assertEqual((out["interval"]["lower"], out["interval"]["upper"]), (2, 7))

    def test_deterministic(self):
        r, s = record([95, 95, 95])
        out = analyze(r, s, "rhs_evals", deterministic=True, iid_seed_design=True)
        self.assertEqual(out["median_difference"], 95)
        self.assertIsNone(out["interval"])
        self.assertEqual(out["status"], "deterministic_observations_only")

    def test_missing_pair(self):
        r, s = record([1, 2, 3])
        r["repeats"].pop()
        out = analyze(r, s, "sim_ms", iid_seed_design=True)
        self.assertEqual(out["valid_pairs"], 2)
        self.assertEqual(out["excluded"][0]["seed"], s[0])
        self.assertIsNone(out["median_difference"])
        self.assertIsNone(out["interval"])

    def test_failed_gate(self):
        r, s = record([1, 2, 3])
        r["repeats"][0]["gates_passed"] = False
        out = analyze(r, s, "sim_ms")
        self.assertEqual(out["status"], "incomplete_or_failed_reproduction")
        self.assertIsNone(out["median_difference"])

    def test_reproduction_failed_even_if_rows_ok(self):
        r, s = record([1, 2, 3])
        r["passed"] = False
        self.assertIsNone(analyze(r, s, "sim_ms")["median_difference"])

    def test_invalid_metric(self):
        for bad in (True, float("nan"), -1, None, "1"):
            r, s = record([1, 2, 3])
            r["repeats"][0]["metrics"]["sim_ms"] = bad
            self.assertEqual(analyze(r, s, "sim_ms")["valid_pairs"], 2)

    def test_bad_seed_and_duplicates(self):
        r, s = record([1, 2, 3])
        for seeds in ([101, 101], [True], []):
            with self.assertRaises(ValueError):
                analyze(r, seeds, "sim_ms")
        r["repeats"].append(r["repeats"][0])
        with self.assertRaises(ValueError):
            analyze(r, s, "sim_ms")

    def test_no_implicit_iid(self):
        r, s = record(list(range(10)))
        self.assertIsNone(analyze(r, s, "sim_ms")["interval"])

if __name__ == "__main__":
    unittest.main()
