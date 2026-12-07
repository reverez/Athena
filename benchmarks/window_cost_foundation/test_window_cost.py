import unittest
from dataclasses import replace
from window_cost import Assumption, windows, summarize, scenario

REQUESTS = (
    (((0, 1), (0,)), ((1, 2), (0,)), ((2, 3), (1,))),
    (((0, 1), (0,)),),
)
SIZES = (100, 200)

def records(width):
    return windows(REQUESTS, SIZES, 4, width)

def assumptions():
    return {1: Assumption(1, 10, 2, 0.5, 10000),
            2: Assumption(1.5, 10, 2, 0.5, 10000)}

class TestWindowCost(unittest.TestCase):
    def test_mixed_sizes_and_union(self):
        w = records(2)[0]
        self.assertEqual((w.token_expert_bytes, w.union_expert_bytes), (800, 500))
        self.assertEqual(summarize(records(2))["within_window_union_bytes"], 1300)
        self.assertAlmostEqual(summarize(records(2))["within_window_reuse_fraction"], 0.1875)

    def test_width_one_no_reuse(self):
        self.assertEqual(summarize(records(1))["within_window_reuse_fraction"], 0)

    def test_request_boundaries_and_tail(self):
        self.assertEqual([(w.request, w.start, w.length) for w in records(2)],
                         [(0, 0, 2), (0, 2, 1), (1, 0, 1)])
        self.assertEqual([w.length for w in records(99)], [3, 1])

    def test_distinct_layers_not_shared(self):
        self.assertEqual(windows(((((0,), (0,)),),), SIZES, 4, 1)[0].union_expert_bytes, 300)

    def test_invalid_routes(self):
        for bad in (
            ((((0, 0), (0,)),),), ((((4,), (0,)),),),
            ((((True,), (0,)),),), ((((0,),),),), ((),),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                windows(bad, SIZES, 4, 2)

    def test_invalid_geometry(self):
        for size, count, width in (((0, 200), 4, 2), (SIZES, True, 2), (SIZES, 4, 0)):
            with self.assertRaises(ValueError):
                windows(REQUESTS, size, count, width)

    def test_cost_weighted_by_emitted_tokens(self):
        out = scenario(records(2), assumptions())
        self.assertEqual(out["evidence"], "hypothetical_not_calibrated")
        self.assertEqual(out["expected_emitted_tokens"], 3.5)
        self.assertEqual(out["assumed_read_bytes"], 650)
        self.assertAlmostEqual(out["serial_assumed_ms"], 103)
        self.assertAlmostEqual(out["scenario_tokens_per_second"], 3500 / 103)

    def test_tail_assumptions_required(self):
        with self.assertRaises(ValueError):
            scenario(records(2), {2: assumptions()[2]})

    def test_invalid_cost_assumptions(self):
        a = assumptions()
        for changes in ({"emitted_tokens": 4}, {"resident_fraction": 1.1},
                        {"read_bytes_per_second": 0}, {"fixed_ms": float("nan")},
                        {"per_position_ms": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                scenario(records(2), {1: a[1], 2: replace(a[2], **changes)})

    def test_zero_cost_rejected(self):
        a = Assumption(1, 0, 0, 1, 10000)
        with self.assertRaises(ValueError):
            scenario(records(2), {1: a, 2: a})

if __name__ == "__main__":
    unittest.main()
