"""Exercise matrix continuation rules with offline launcher and receipt stubs."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("matrix", Path(__file__).with_name("Run-ResourceMatrix.py"))
matrix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(matrix)


class MatrixSafetyTests(unittest.TestCase):
    def run_matrix(self, outcome, authority=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = root / "plan.json"
            plan.write_text(json.dumps({"settle_s": 0, "arms": [
                {"id": name, "suite": "repair", "context": 4096} for name in ("first", "next")
            ]}), encoding="utf-8")
            launches = []

            def launch(cmd, **kwargs):
                name = cmd[cmd.index("--output-name") + 1]
                launches.append(name)
                parent = root / "experiments" / name
                parent.mkdir()
                rc, receipt = outcome(len(launches))
                if receipt is not None:
                    (parent / "supervisor.json").write_text(json.dumps(receipt), encoding="utf-8")
                return types.SimpleNamespace(returncode=rc)

            with (patch.object(matrix, "ROOT", root),
                  patch.object(matrix.lease, "inspect", return_value=authority or {
                      "barrier": None, "stale": False, "holder": None}),
                  patch.object(matrix, "engines_running", return_value=[]),
                  patch.object(matrix.psutil, "virtual_memory", return_value=types.SimpleNamespace(available=20 << 30)),
                  patch.object(matrix.subprocess, "run", side_effect=launch),
                  contextlib.redirect_stdout(io.StringIO())):
                code = matrix.main(["--plan", str(plan)])
            receipt, = root.glob("experiments/resource-matrix-*/matrix.json")
            return code, launches, json.loads(receipt.read_text(encoding="utf-8"))

    def test_failed_or_missing_cleanup_stops_the_matrix(self):
        for rc, receipt in [(4, {"abort": {"reason": "stub"}}), (0, None),
                            (0, {"cleanup_ok": True, "lease_released": None})]:
            with self.subTest(rc=rc, receipt=receipt):
                code, launches, entries = self.run_matrix(lambda index: (rc, receipt))
                self.assertNotEqual(code, 0)
                self.assertEqual(len(launches), 1)
                self.assertEqual(len(entries), 1)

    def test_clean_settlement_allows_next_arm(self):
        code, launches, entries = self.run_matrix(
            lambda index: (0, {"cleanup_ok": True, "lease_released": True}))
        self.assertEqual(code, 0)
        self.assertEqual(len(set(launches)), 2)
        self.assertEqual([entry["status"] for entry in entries], ["ok", "ok"])

    def test_recovery_refuses_before_first_launch(self):
        code, launches, entries = self.run_matrix(None, {"barrier": {"reason": "fixture"}, "stale": False})
        self.assertEqual(code, 2)
        self.assertEqual(launches, [])
        self.assertIn("recovery required", entries[0]["status"])


if __name__ == "__main__":
    unittest.main()
