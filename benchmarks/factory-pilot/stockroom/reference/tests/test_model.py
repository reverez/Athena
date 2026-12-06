import unittest

from stockroom import model, reports
from stockroom.errors import StockError


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.data = model.empty()
        model.add(self.data, "BLT-0001", " Bolt ", "pcs", "10", "5")
        model.add(self.data, "CBL-0002", "Cable", "m")

    def test_add_validation(self):
        with self.assertRaisesRegex(StockError, "already exists"):
            model.add(self.data, "BLT-0001", "x", "pcs")
        with self.assertRaisesRegex(StockError, "invalid SKU"):
            model.add(self.data, "blt-1", "x", "pcs")
        with self.assertRaisesRegex(StockError, "invalid name"):
            model.add(self.data, "NEW-0001", "   ", "pcs")
        self.assertEqual(self.data["items"]["BLT-0001"]["name"], "Bolt")

    def test_issue_alphabetical_and_logs(self):
        model.receive(self.data, "BLT-0001", "3", "B01")
        model.receive(self.data, "BLT-0001", "2", "A01")
        model.issue(self.data, "BLT-0001", "4")
        self.assertEqual(self.data["items"]["BLT-0001"]["locations"], {"B01": "1"})
        _, entries = model.history(self.data, "BLT-0001")
        self.assertEqual([(e["action"], e["location"]) for e in entries[:2]], [("issue", "B01"), ("issue", "A01")])

    def test_insufficient(self):
        model.receive(self.data, "BLT-0001", "3", "A01")
        with self.assertRaisesRegex(StockError, r"have 3, need 4"):
            model.issue(self.data, "BLT-0001", "4")
        with self.assertRaisesRegex(StockError, r"at A02 \(have 0, need 1\)"):
            model.issue(self.data, "BLT-0001", "1", "A02")

    def test_move_and_count(self):
        model.receive(self.data, "CBL-0002", "5", "A01")
        model.move(self.data, "CBL-0002", "1.25", "A01", "C03")
        model.count(self.data, "CBL-0002", "A01", "3")
        it = self.data["items"]["CBL-0002"]
        self.assertEqual(it["locations"], {"A01": "3", "C03": "1.25"})
        with self.assertRaisesRegex(StockError, "same"):
            model.move(self.data, "CBL-0002", "1", "A01", "A01")

    def test_low_order_quantity(self):
        model.receive(self.data, "BLT-0001", "3", "A01")
        self.assertEqual(reports.low_lines(self.data), ["BLT-0001 3 10 pcs"])
        model.receive(self.data, "BLT-0001", "7", "A01")
        self.assertEqual(reports.low_lines(self.data), ["BLT-0001 10 5 pcs"])
        model.receive(self.data, "BLT-0001", "1", "A01")
        self.assertEqual(reports.low_lines(self.data), [])


if __name__ == "__main__":
    unittest.main()
