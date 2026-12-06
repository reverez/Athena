import json
from pathlib import Path
import unittest

KEYS = {"default_batch": int, "malformed_line_exception": str, "write_call_chain": list, "import_cycle": list,
        "dead_functions": list, "duplicate_bug_function": str, "sample_records_written": int}


class AnalysisShapeTest(unittest.TestCase):
    def test_shape(self):
        data = json.loads((Path(__file__).parent / "analysis.json").read_text(encoding="utf-8"))
        self.assertEqual(set(data), set(KEYS))
        for key, kind in KEYS.items():
            self.assertIsInstance(data[key], kind, key)
            if kind is list:
                self.assertTrue(all(isinstance(x, str) for x in data[key]), key)
        self.assertEqual(len(data["import_cycle"]), 2)


if __name__ == "__main__":
    unittest.main()
