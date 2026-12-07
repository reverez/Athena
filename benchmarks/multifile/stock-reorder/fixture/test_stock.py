import unittest

from stock import daily_demand, load_catalog


class StockTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog([{"sku": "A", "pack_size": 1, "lead_days": 3},
                                     {"sku": "B", "pack_size": 1, "lead_days": 3}])

    def test_demand(self):
        self.assertEqual(daily_demand([1, 2, 3]), 2)

    def test_orders_what_is_short(self):
        from stock import reorder_plan
        plan = reorder_plan(self.catalog, {"A": 4, "B": 100}, {"A": [2] * 7, "B": [2] * 7})
        self.assertEqual(plan, [("A", 6)])

    def test_nothing_to_order(self):
        from stock import reorder_plan
        self.assertEqual(reorder_plan(self.catalog, {"A": 50, "B": 50}, {"A": [1] * 7, "B": [1] * 7}), [])


if __name__ == "__main__":
    unittest.main()
