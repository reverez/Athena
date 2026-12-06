import datetime
from decimal import Decimal
import unittest

from billing import charge, invoice, parse_readings, usage_by_meter


class BillingTests(unittest.TestCase):
    def test_parse(self):
        rs = parse_readings("A-7,2026-01-01,100\nA-7, 2026-02-01 , 220\n")
        self.assertEqual([(r.meter, r.day, r.value) for r in rs],
                         [("A-7", datetime.date(2026, 1, 1), 100), ("A-7", datetime.date(2026, 2, 1), 220)])

    def test_field_count_error_has_line_number(self):
        with self.assertRaises(ValueError) as e:
            parse_readings("A-7,2026-01-01,100\nA-7,2026-02-01\n")
        self.assertTrue(str(e.exception).startswith("line 2: "), str(e.exception))

    def test_usage_in_order(self):
        rs = parse_readings("A-7,2026-01-01,100\nA-7,2026-02-01,180\nA-7,2026-03-01,220\n")
        self.assertEqual(usage_by_meter(rs), {"A-7": 120})

    def test_charge(self):
        self.assertEqual(charge(50), Decimal("15.00"))
        self.assertEqual(charge(120), Decimal("30.00"))

    def test_invoice(self):
        self.assertEqual(invoice("A-7,2026-01-01,100\nA-7,2026-02-01,220\n"), ["A-7: 120 kWh, $30.00"])


if __name__ == "__main__":
    unittest.main()
