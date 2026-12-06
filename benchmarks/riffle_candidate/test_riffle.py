"""Public development controls only; not independent or held-out evaluation."""
from fractions import Fraction
from math import factorial
from pathlib import Path
import json
import subprocess
import sys
import unittest

from riffle import VERSION, distance, eulerian_row, record

SCRIPT = Path(__file__).with_name("riffle.py")


class CandidateTests(unittest.TestCase):
    def test_known_eulerian_rows(self):
        self.assertEqual(eulerian_row(1), (1,))
        self.assertEqual(eulerian_row(2), (1, 1))
        self.assertEqual(eulerian_row(3), (1, 4, 1))
        self.assertEqual(eulerian_row(4), (1, 11, 11, 1))

    def test_row_mass_and_symmetry(self):
        for n in range(1, 13):
            row = eulerian_row(n)
            self.assertEqual(len(row), n)
            self.assertEqual(row, row[::-1])
            self.assertEqual(sum(row), factorial(n))

    def test_single_card(self):
        for m in (0, 1, 20):
            self.assertEqual(distance(1, m), Fraction(0))

    def test_no_shuffle(self):
        for n in range(1, 9):
            self.assertEqual(distance(n, 0), 1 - Fraction(1, factorial(n)))

    def test_two_cards(self):
        for m in range(0, 6):
            self.assertEqual(distance(2, m), Fraction(1, 2 ** (m + 1)))

    def test_three_cards_one_riffle(self):
        self.assertEqual(distance(3, 1), Fraction(1, 3))

    def test_small_case_monotonicity(self):
        for n in range(2, 9):
            values = [distance(n, m) for m in range(6)]
            self.assertTrue(all(a >= b for a, b in zip(values, values[1:])))
            self.assertTrue(all(0 <= x <= 1 for x in values))

    def test_invalid_arguments(self):
        for n, m in [(True, 1), (3, False), (0, 1), (105, 1), (3, -1),
                     (3, 21), (2.0, 1), (3, "1")]:
            with self.subTest(n=n, m=m), self.assertRaises(ValueError):
                distance(n, m)

    def test_exact_record(self):
        self.assertEqual(record(2, 1), {"schema": VERSION, "cards": 2,
                         "riffles": 1, "numerator": "1", "denominator": "4"})

    def test_cli_valid(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT),
                                 "--cards", "2", "--riffles", "1"],
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), record(2, 1))
        self.assertEqual(result.stderr, "")

    def test_cli_rejects_malformed(self):
        for n in ("01", "-1", "105", "1.0", "9" * 100, "２"):
            with self.subTest(n=n):
                result = subprocess.run([sys.executable, "-B", str(SCRIPT),
                                         "--cards", n, "--riffles", "1"],
                                        capture_output=True, text=True, timeout=5)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
