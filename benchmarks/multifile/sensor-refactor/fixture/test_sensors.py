import unittest

from sensors import alerts_for, average_celsius
from sensors.convert import to_celsius


class SensorTest(unittest.TestCase):
    def test_convert(self):
        self.assertAlmostEqual(to_celsius(212, "F"), 100.0)
        self.assertAlmostEqual(to_celsius(273.15, "k"), 0.0)

    def test_average_mixed_units(self):
        self.assertEqual(average_celsius([(20, "C"), (293.15, "K"), (68, "F")]), 20.0)

    def test_alerts_lowercase_and_strict(self):
        self.assertEqual(alerts_for([(30, "c"), (25, "C"), (86.0, "f")], 25), [0, 2])

    def test_unknown_unit(self):
        with self.assertRaises(ValueError):
            alerts_for([(1, "R")], 0)
