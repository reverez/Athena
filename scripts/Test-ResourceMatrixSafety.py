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
            lambda index: (0, {"cleanup_ok": True, "lease_released": True, "warnings": []}))
        self.assertEqual(code, 0)
        self.assertEqual(len(set(launches)), 2)
        self.assertEqual([entry["status"] for entry in entries], ["ok", "ok"])

    def test_supervisor_warning_stops_before_the_next_arm(self):
        # #70: a warned arm that exited 0 with verified cleanup used to be followed by the next arm.
        reasons = ["available RAM 3.1 GiB < 3.5 GiB", "page writes 210 MiB/s"]
        code, launches, entries = self.run_matrix(
            lambda index: (0, {"cleanup_ok": True, "lease_released": True, "warnings": reasons}))
        self.assertNotEqual(code, 0)
        self.assertEqual(len(launches), 1)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["status"], "stopped: supervisor warning: " + "; ".join(reasons))
        self.assertEqual(entries[0]["supervisor"]["warnings"], reasons)

    def test_warning_on_a_later_arm_stops_there(self):
        code, launches, entries = self.run_matrix(
            lambda index: (0, {"cleanup_ok": True, "lease_released": True,
                               "warnings": [] if index == 1 else ["GPU 88 C"]}))
        self.assertNotEqual(code, 0)
        self.assertEqual(len(launches), 2)
        self.assertEqual([entry["status"] for entry in entries], ["ok", "stopped: supervisor warning: GPU 88 C"])

    def test_missing_or_malformed_warnings_fail_closed(self):
        for warnings in (None, "low RAM", {"reason": "x"}, [1], ["ok", None]):
            receipt = {"cleanup_ok": True, "lease_released": True}
            if warnings is not None:
                receipt["warnings"] = warnings
            with self.subTest(warnings=warnings):
                code, launches, entries = self.run_matrix(lambda index: (0, receipt))
                self.assertNotEqual(code, 0)
                self.assertEqual(len(launches), 1)
                self.assertEqual(entries[0]["status"], "stopped: supervisor warnings missing or malformed")

    def test_abort_and_settlement_stops_keep_their_status(self):
        # The cleanup and lease checks still decide first; the warning check is an additional stop.
        for receipt in ({"abort": {"reason": "stub"}, "cleanup_ok": True, "lease_released": True, "warnings": ["x"]},
                        {"cleanup_ok": False, "lease_released": True, "warnings": []}):
            with self.subTest(receipt=receipt):
                code, launches, entries = self.run_matrix(lambda index: (0, receipt))
                self.assertEqual(code, 3)
                self.assertEqual(len(launches), 1)
                self.assertEqual(entries[0]["status"], "stopped: cleanup or lease settlement unverified")

    def test_recovery_refuses_before_first_launch(self):
        code, launches, entries = self.run_matrix(None, {"barrier": {"reason": "fixture"}, "stale": False})
        self.assertEqual(code, 2)
        self.assertEqual(launches, [])
        self.assertIn("recovery required", entries[0]["status"])


if __name__ == "__main__":
    unittest.main()
