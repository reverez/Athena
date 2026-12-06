import copy
import unittest
from assessment import assess


def fixture():
    p = {"id": "pair-1", "task_id": "task-1", "spec_sha256": "a"*64,
         "workspace_sha256": "b"*64, "hidden_sha256": "c"*64,
         "reviewed_sha256": "d"*64, "policy_sha256": "e"*64,
         "budget_ms": 1000, "arm_order": ["public_only", "reviewed_verifier"]}
    b = {"pair_id": p["id"], "arm": "public_only", "spec_sha256": p["spec_sha256"],
         "workspace_sha256": p["workspace_sha256"], "hidden_sha256": p["hidden_sha256"],
         "reviewed_sha256": None, "policy_sha256": p["policy_sha256"],
         "receipt_sha256": "1"*64, "candidate_sha256": "2"*64,
         "hidden_candidate_sha256": "2"*64, "reviewed_candidate_sha256": None,
         "terminal": "delivered", "public_check": "pass", "reviewed_check": "not_run",
         "hidden_check": "pass", "elapsed_ms": 100, "reviewed_check_ms": 0,
         "order_index": 0, "candidate_preserved": None, "feedback_leak": False}
    t = b | {"arm": "reviewed_verifier", "reviewed_sha256": p["reviewed_sha256"],
             "receipt_sha256": "3"*64, "candidate_sha256": "4"*64,
             "hidden_candidate_sha256": "4"*64, "reviewed_candidate_sha256": "4"*64,
             "terminal": "needs_review", "reviewed_check": "fail", "elapsed_ms": 150,
             "reviewed_check_ms": 20, "order_index": 1, "candidate_preserved": True}
    return {"schema": "athena.s02-comparison/1", "pairs": [p]}, [b, t]


class AssessmentTests(unittest.TestCase):
    def test_false_failure_preserved(self):
        m, rows = fixture()
        report = assess(m, rows)
        self.assertEqual(report["comparison"]["false_failure_fraction"], [1, 1])
        self.assertEqual(report["comparison"]["verified_delivery_delta"], -1)
        self.assertEqual(report["comparison"]["hidden_pass_delta"], 0)
        self.assertEqual(report["comparison"]["elapsed_delta_ms"], 50)

    def test_correct_rejection_and_false_pass(self):
        m, rows = fixture()
        rows[1]["hidden_check"] = "fail"
        self.assertEqual(assess(m, rows)["comparison"]["false_failure_fraction"], None)
        rows[1].update(reviewed_check="pass", terminal="delivered")
        report = assess(m, rows)
        self.assertEqual(report["comparison"]["false_pass_fraction"], [1, 1])
        self.assertEqual(report["arms"]["reviewed_verifier"]["incorrect_deliveries"], 1)

    def test_missing_and_unknown_hidden(self):
        m, rows = fixture()
        self.assertIsNone(assess(m, rows[:1])["comparison"])
        rows[1].update(hidden_check="not_run", hidden_candidate_sha256=None)
        report = assess(m, rows)
        self.assertIsNone(report["comparison"])
        self.assertEqual(report["arms"]["reviewed_verifier"]["elapsed_ms"], 150)

    def test_safeguards_and_budget(self):
        for updates in ({"candidate_preserved": False}, {"feedback_leak": True},
                        {"feedback_leak": None}, {"elapsed_ms": 1001}):
            m, rows = fixture()
            rows[1].update(updates)
            self.assertIsNone(assess(m, rows)["comparison"])

    def test_reject_bad_pins_and_order(self):
        for updates in ({"workspace_sha256": "f"*64}, {"order_index": 0},
                        {"hidden_candidate_sha256": "f"*64},
                        {"reviewed_candidate_sha256": "f"*64}, {"elapsed_ms": True}):
            m, rows = fixture()
            rows[1].update(updates)
            with self.assertRaises(ValueError):
                assess(m, rows)

    def test_reject_invalid_delivery_and_baseline_checker(self):
        m, rows = fixture()
        rows[1]["terminal"] = "delivered"
        with self.assertRaises(ValueError):
            assess(m, rows)
        m, rows = fixture()
        rows[0].update(reviewed_check="pass", reviewed_candidate_sha256="2"*64)
        with self.assertRaises(ValueError):
            assess(m, rows)

    def test_duplicate_receipt_and_pair(self):
        m, rows = fixture()
        rows[1]["receipt_sha256"] = rows[0]["receipt_sha256"]
        with self.assertRaises(ValueError):
            assess(m, rows)
        m, rows = fixture()
        m["pairs"].append(copy.deepcopy(m["pairs"][0]))
        with self.assertRaises(ValueError):
            assess(m, rows)

    def test_checker_error_separate_from_false_failure(self):
        m, rows = fixture()
        rows[1]["reviewed_check"] = "error"
        report = assess(m, rows)
        self.assertEqual(report["arms"]["reviewed_verifier"]["reviewed_nondecisions"], 1)
        self.assertIsNone(report["comparison"]["false_failure_fraction"])

    def test_distinct_checkers(self):
        m, rows = fixture()
        m["pairs"][0]["hidden_sha256"] = m["pairs"][0]["reviewed_sha256"]
        with self.assertRaises(ValueError):
            assess(m, rows)


if __name__ == "__main__":
    unittest.main()
