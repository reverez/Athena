import unittest

from tickets.order import parse_order
from tickets.pricing import quote


class OrderTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_order("2 adult\n1 child\n"), {"adult": 2, "child": 1})


class QuoteTest(unittest.TestCase):
    def test_single_adult(self):
        self.assertEqual(quote({"adult": 1}, "mon"), 1200)

    def test_family(self):
        self.assertEqual(quote({"adult": 2, "child": 2}, "sat"), 3000)
