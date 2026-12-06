import unittest
from decimal import Decimal

from stockroom import quantities
from stockroom.errors import StockError


class QuantityTest(unittest.TestCase):
    def test_parse_and_show(self):
        self.assertEqual(quantities.parse("1.5", "m"), Decimal("1.5"))
        self.assertEqual(quantities.show(Decimal("1.5"), "m"), "1.50")
        self.assertEqual(quantities.show(Decimal("12"), "pcs"), "12")
        self.assertEqual(quantities.show_signed(Decimal("-1.5"), "kg"), "-1.50")
        self.assertEqual(quantities.show_signed(Decimal("0"), "pcs"), "+0")

    def test_rejections(self):
        for text, unit in (("0", "pcs"), ("-1", "m"), ("1e3", "m"), ("1.234", "kg"), ("2.0", "pcs"), ("", "m")):
            with self.subTest(text=text, unit=unit), self.assertRaisesRegex(StockError, "invalid quantity"):
                quantities.parse(text, unit)

    def test_zero_allowed_for_counts(self):
        self.assertEqual(quantities.parse("0", "pcs", allow_zero=True), 0)

    def test_exact_decimal(self):
        total = sum((quantities.parse(x, "m") for x in ("0.10", "0.20")), Decimal(0))
        self.assertEqual(quantities.show(total, "m"), "0.30")


if __name__ == "__main__":
    unittest.main()
