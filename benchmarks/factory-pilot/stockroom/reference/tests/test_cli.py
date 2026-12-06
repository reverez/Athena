import io
import json
import os
import tempfile
import unittest

from stockroom.cli import main


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.store = os.path.join(self.dir, "s.json")

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        code = main(["--store", self.store, *argv], out, err)
        return code, out.getvalue(), err.getvalue()

    def test_failed_command_leaves_store_unchanged(self):
        self.run_cli("add", "BLT-0001", "Bolt", "--unit", "pcs")
        self.run_cli("receive", "BLT-0001", "2", "A01")
        with open(self.store, "rb") as f:
            before = f.read()
        code, out, err = self.run_cli("issue", "BLT-0001", "3")
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith("error: insufficient stock"))
        with open(self.store, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_list_json(self):
        self.run_cli("add", "CBL-0002", "Cable", "--unit", "m")
        self.run_cli("receive", "CBL-0002", "1.5", "A01")
        code, out, _ = self.run_cli("list", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)[0]["locations"], {"A01": "1.50"})

    def test_import_all_or_nothing(self):
        self.run_cli("add", "BLT-0001", "Bolt", "--unit", "pcs")
        path = os.path.join(self.dir, "r.csv")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write("sku,qty,location,ref\nBLT-0001,2,A01,\n\nBLT-0001,0,A01,x\n")
        code, _, err = self.run_cli("import-receipts", path)
        self.assertEqual((code, err.strip()), (1, "error: line 4: invalid quantity '0'"))
        code, out, _ = self.run_cli("list")
        self.assertEqual(out.strip(), "BLT-0001 0 pcs Bolt")

    def test_corrupt_store(self):
        with open(self.store, "w", encoding="utf-8") as f:
            f.write("{not json")
        code, _, err = self.run_cli("list")
        self.assertEqual((code, err.strip()), (1, f"error: cannot read store {self.store}"))


if __name__ == "__main__":
    unittest.main()
