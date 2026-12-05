import unittest

from ledger import totals_by_destination


class LedgerTest(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(totals_by_destination(["OSL;1 kg", "OSL;250 g", "LIS;2 kg"]),
                         {"OSL": 1250, "LIS": 2000})

    def test_spacing_and_pounds(self):
        self.assertEqual(totals_by_destination(["  osl ;  2 lb ", "OSL; 1 kg"]), {"OSL": 1907})

    def test_comments_and_blank_lines(self):
        manifest = ["# morning run", "", "LIS; 500 g", "   "]
        self.assertEqual(totals_by_destination(manifest), {"LIS": 500})

    def test_unknown_unit(self):
        with self.assertRaises(ValueError):
            totals_by_destination(["OSL; 3 stone"])
