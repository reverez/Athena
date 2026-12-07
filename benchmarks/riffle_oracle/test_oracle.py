"""Public development controls. No actual registered research target."""
from fractions import Fraction
import json
import unittest

from oracle import (compare_rounded, enumerate_inverse, oracle,
                    parse_candidate, verify_candidate)


def sample(**updates):
    return json.dumps({"schema": "athena-riffle-candidate-v1", "cards": 2,
                       "riffles": 1, "numerator": "1", "denominator": "4"} |
                      updates).encode("utf-8")


class OracleTests(unittest.TestCase):
    def test_independent_enumeration(self):
        for n in range(1, 7):
            for m in range(3):
                with self.subTest(n=n, m=m):
                    self.assertEqual(oracle(n, m), enumerate_inverse(n, m))

    def test_public_controls(self):
        self.assertEqual(oracle(1, 0), 0)
        self.assertEqual(oracle(2, 1), Fraction(1, 4))
        self.assertEqual(oracle(3, 0), Fraction(5, 6))
        self.assertEqual(oracle(3, 1), Fraction(1, 3))

    def test_bounds(self):
        for n, m in ((0, 1), (105, 1), (True, 1), (2, False), (2, 21)):
            with self.subTest(n=n, m=m), self.assertRaises(ValueError):
                oracle(n, m)
        for n, m in ((7, 1), (2, 3)):
            with self.assertRaises(ValueError):
                enumerate_inverse(n, m)

    def test_accept_exact_candidate(self):
        self.assertEqual(parse_candidate(sample(), 2, 1), Fraction(1, 4))
        self.assertEqual(verify_candidate(sample(), 2, 1, exit_code=0),
                         {"passed": True, "reason": "exact_match"})

    def test_wrong_fraction_rejected(self):
        self.assertEqual(verify_candidate(sample(numerator="1", denominator="3"),
                                         2, 1, exit_code=0)["reason"],
                         "wrong_fraction")

    def test_wrong_input_and_schema(self):
        for raw in (sample(cards=3), sample(riffles=True), sample(cards=2.0),
                    sample(schema="other"), sample(extra=1)):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_candidate(raw, 2, 1)

    def test_strict_fraction_parts(self):
        for n, d in (("2", "8"), ("1", "0"), ("05", "9"), ("-1", "4"),
                     ("1", "４"), (1, "4"), ("5", "4"), ("0", "4"),
                     ("9" * 1201, "4"), ("1e0", "4")):
            with self.subTest(n=str(n)[:20], d=d), self.assertRaises(ValueError):
                parse_candidate(sample(numerator=n, denominator=d), 2, 1)

    def test_malformed_output(self):
        for raw in (b"{}", b"[]", b"\xff", b" " * 8193, b"{}{}",
                    sample()[:-1] + b', "cards":2}',
                    sample().replace(b'"cards": 2', b'"cards": NaN')):
            with self.assertRaises(ValueError):
                parse_candidate(raw, 2, 1)
        with self.assertRaises(ValueError):
            parse_candidate(sample().decode(), 2, 1)

    def test_exit_failure_not_accepted(self):
        for code in (1, -1, False, None):
            self.assertFalse(verify_candidate(sample(), 2, 1, exit_code=code)["passed"])

    def test_rounding(self):
        self.assertEqual(compare_rounded(Fraction(1, 3), "0.333", 3), "within_rounding")
        self.assertEqual(compare_rounded(Fraction(1, 3), "0.330", 3), "outside_rounding")
        self.assertEqual(compare_rounded(Fraction(1, 8), "0.12", 2), "rounding_tie_review")
        for text in ("0.33", "1.001", "NaN", "3.330"):
            with self.assertRaises(ValueError):
                compare_rounded(Fraction(1, 3), text, 3)


if __name__ == "__main__":
    unittest.main()
