"""Synthetic comparison cases, not measured optimization results."""
import copy
import hashlib
import unittest

from review import Invalid, assess


def h(s):
    return hashlib.sha256(s.encode()).hexdigest()


def fixture():
    pins = {k + "_sha256": h(k) for k in ("baseline", "evaluator", "scope", "conditions")}
    plan = {**pins, "search_seeds": [1, 2], "fresh_seeds": [3, 4],
            "budget": {"evaluations": 20, "wall_ms": 10000, "inference_requests": 0},
            "direction": "minimize", "min_gain_bps": 500, "baseline_fresh": [100, 100]}
    arms = []
    for strategy, value in (("sequential", 90), ("tree", 80), ("evolutionary", 89)):
        winner, loser = h(strategy + "-winner"), h(strategy + "-loser")
        arms.append({**pins, "strategy": strategy, "search_seeds": [1, 2], "fresh_seeds": [3, 4],
                     "budget": dict(plan["budget"]), "complete": True,
                     "spent": {"evaluations": 10, "wall_ms": 5000, "inference_requests": 0},
                     "attempts": [
                         {"candidate_sha256": loser, "parent_sha256": pins["baseline_sha256"],
                          "outcome": "crash", "receipt_sha256": h(strategy + "-crash")},
                         {"candidate_sha256": winner, "parent_sha256": pins["baseline_sha256"],
                          "outcome": "pass", "receipt_sha256": h(strategy + "-pass")},
                     ],
                     "final": {"candidate_sha256": winner, "fresh_scores": [value, value],
                               "gates_pass": True, "receipt_sha256": h(strategy + "-fresh")}})
    return plan, arms


class ReviewTests(unittest.TestCase):
    def test_only_material_gain_over_sequential_is_reviewable(self):
        p, a = fixture()
        r = assess(p, a)
        self.assertEqual(r["eligible_for_further_review"], ["tree"])
        self.assertEqual(r["arms"]["tree"]["gain_bps"], 2000)
        self.assertEqual(r["arms"]["tree"]["failures"], 1)
        self.assertFalse(r["promotion_authorized"])

    def test_maximize_and_threshold(self):
        p, a = fixture()
        p["direction"] = "maximize"
        for arm, score in zip(a, (110, 120, 111)):
            arm["final"]["fresh_scores"] = [score, score]
        self.assertEqual(assess(p, a)["eligible_for_further_review"], ["tree"])
        p["min_gain_bps"] = 1000
        self.assertEqual(assess(p, a)["eligible_for_further_review"], [])

    def test_correctness_gate_and_regression(self):
        p, a = fixture()
        a[1]["final"]["gates_pass"] = False
        self.assertEqual(assess(p, a)["eligible_for_further_review"], [])
        self.assertIsNone(assess(p, a)["arms"]["tree"]["fresh_median"])
        a[1]["final"].update(gates_pass=True, fresh_scores=[110, 110])
        self.assertEqual(assess(p, a)["eligible_for_further_review"], [])

    def test_budget_breaches_and_incomplete(self):
        p, a = fixture()
        for cost, value in (("evaluations", 21), ("wall_ms", 10001), ("inference_requests", 1)):
            rows = copy.deepcopy(a)
            rows[1]["spent"][cost] = value
            result = assess(p, rows)
            self.assertEqual(result["status"], "incomplete_or_overbudget_no_comparison")
            self.assertNotIn("eligible_for_further_review", result)
        a[1]["complete"] = False
        self.assertEqual(assess(p, a)["status"], "incomplete_or_overbudget_no_comparison")
        self.assertEqual(assess(p, a[:-1])["status"], "incomplete_no_comparison")

    def test_mismatched_pins_or_conditions(self):
        p, a = fixture()
        for field in ("baseline_sha256", "evaluator_sha256", "scope_sha256", "conditions_sha256",
                      "search_seeds", "fresh_seeds", "budget"):
            rows = copy.deepcopy(a)
            rows[1][field] = None
            with self.subTest(field=field), self.assertRaisesRegex(Invalid, "unmatched"):
                assess(p, rows)

    def test_fresh_seeds_and_invalid_scores(self):
        p, a = fixture()
        p["fresh_seeds"] = [2, 4]
        with self.assertRaisesRegex(Invalid, "overlap"):
            assess(p, a)
        for v in (0, -1, True, float("nan"), "80"):
            p, a = fixture()
            a[1]["final"]["fresh_scores"][0] = v
            with self.assertRaisesRegex(Invalid, "fresh scores"):
                assess(p, a)

    def test_lineage_and_declared_costs(self):
        p, a = fixture()
        rows = copy.deepcopy(a)
        rows[1]["attempts"][1]["parent_sha256"] = h("missing")
        with self.assertRaisesRegex(Invalid, "missing parent"):
            assess(p, rows)
        rows = copy.deepcopy(a)
        rows[1]["final"]["candidate_sha256"] = rows[1]["attempts"][0]["candidate_sha256"]
        with self.assertRaisesRegex(Invalid, "passing search candidate"):
            assess(p, rows)
        rows = copy.deepcopy(a)
        rows[1]["spent"]["evaluations"] = 3
        with self.assertRaisesRegex(Invalid, "reproduction cost"):
            assess(p, rows)
        a[1]["spent"]["evaluations"] = 1
        with self.assertRaisesRegex(Invalid, "attempt cost"):
            assess(p, a)

    def test_no_new_authority_or_input_mutation(self):
        p, a = fixture()
        before = copy.deepcopy((p, a))
        self.assertFalse(assess(p, a)["promotion_authorized"])
        self.assertEqual((p, a), before)
        self.assertEqual(assess(p, list(reversed(a))), assess(p, a))
        a[1]["approved"] = True
        with self.assertRaisesRegex(Invalid, "invalid arm fields"):
            assess(p, a)


if __name__ == "__main__":
    unittest.main()
