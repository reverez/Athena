"""Offline control benchmark tests with temporary inference authority and a stub engine."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "control_suite", Path(__file__).with_name("Invoke-ControlRepairSuite.py"))
control = importlib.util.module_from_spec(spec)
spec.loader.exec_module(control)


class ControlSupervisionTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix="athena-control-test-"))
        self.root = Path(tmp)
        self.enterContext(patch.dict(os.environ, {"ATHENA_LEASE_DIR": str(self.root / "authority")}))
        self.out = self.root / "receipt"
        self.out.mkdir()
        self.args = control.argparse.Namespace(
            context=4096, port=18972, suite="repair", tasks=["interval", "rolling"],
            feedback_run="older", verified_cases=3, language="statements", seed=42)
        self.engine = self.enterContext(patch.object(control, "Engine"))
        self.engine.return_value.launcher = None
        self.engine.return_value.start.side_effect = self.start_engine
        self.engine.return_value.owned = {}
        self.supervision = self.enterContext(patch.object(control.sr, "Supervision"))
        self.sup = self.supervision.return_value
        self.sup.owned = {}
        self.close_report = {"owned_alive_after": [], "process_workers_alive": []}
        self.sup.close_report = self.close_report
        self.sup.close.return_value = self.close_report
        self.sup.run.side_effect = lambda stage, run, **kw: run(None)
        self.sup.run_tree.return_value = {"returncode": 0, "timed_out": False, "cancelled": False}
        self.verify = self.enterContext(patch.object(control.sr, "stop_and_verify_engine",
                                                      return_value={"ok": True, "problems": []}))
        self.admission = self.enterContext(patch.object(control.sr, "available_gib", return_value=12))
        self.receipt = self.out / "supervisor.json"

    def start_engine(self, **kwargs):
        self.assertEqual(120, kwargs["timeout"])
        self.assertEqual([self.args.port], control.lease.holder()["ports"])
        self.engine.return_value.launcher = object()
        return "stub-gemma"

    def record(self):
        return json.loads(self.receipt.read_text(encoding="utf-8"))

    def run_suite(self):
        return control.run_suite(self.args, self.out)

    def test_launch_owns_lease_and_cleans_up_before_releasing(self):
        release = control.lease.release

        def verify_cleanup(engine, port):
            self.sup.close.assert_called_once_with()
            self.assertIs(engine, self.engine.return_value)
            self.assertEqual(self.args.port, port)
            return {"ok": True, "problems": []}

        def release_after_receipt(*args, **kwargs):
            self.assertTrue(self.record()["cleanup_ok"])
            self.assertIsNone(self.record()["lease_released"])
            return release(*args, **kwargs)

        self.verify.side_effect = verify_cleanup
        with patch.object(control.lease, "release", side_effect=release_after_receipt):
            self.assertEqual(0, self.run_suite())
        self.assertIsNone(control.lease.holder())
        self.assertTrue(self.record()["lease_released"])
        self.assertEqual("stub-gemma", self.record()["model_id"])
        cmd, _, timeout = self.sup.run_tree.call_args.args
        self.assertEqual(360, timeout)
        self.assertEqual(["--feedback-run", "older", "--tasks", "interval", "rolling", "--timeout", "90"], cmd[-7:])

    def test_verified_suite_flags(self):
        self.args.suite = "verified"
        command = control.suite_command(self.args, self.out)
        self.assertTrue(command[2].endswith("Test-RiefVerifiedProgram.py"))
        self.assertEqual(["--cases", "3", "--language", "statements", "--seed", "42"], command[-6:])

    def test_recovery_marker_refuses_before_any_work(self):
        control.lease.require_recovery("a previous cleanup was not proven")
        self.assertEqual(control.sr.EXIT_REFUSED, self.run_suite())
        self.assertEqual("refused", self.record()["status"])
        self.supervision.assert_not_called()
        self.engine.assert_not_called()
        self.verify.assert_not_called()

    def test_live_foreign_holder_is_untouched(self):
        with subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(20)"]) as child:
            try:
                import psutil

                current_owner = control.ownership.identity(psutil.Process(child.pid))
                control.lease.acquire("other", owner=current_owner, port=18971)
                self.assertEqual(control.sr.EXIT_REFUSED, self.run_suite())
                self.assertEqual(current_owner, control.lease.holder()["owner"])
                self.assertIsNone(child.poll())
                self.engine.assert_not_called()
                self.verify.assert_not_called()
                control.lease.release(current_owner)
            finally:
                child.terminate()

    def test_low_ram_refuses_and_releases_without_launch(self):
        self.admission.return_value = 7
        self.assertEqual(control.sr.EXIT_REFUSED, self.run_suite())
        self.engine.assert_not_called()
        self.verify.assert_not_called()
        self.assertIsNone(control.lease.holder())

    def test_partial_start_is_stopped(self):
        def partial(**kwargs):
            self.start_engine(**kwargs)
            raise RuntimeError("startup failed after spawn")

        self.engine.return_value.start.side_effect = partial
        self.assertEqual(control.sr.EXIT_FAILED, self.run_suite())
        self.verify.assert_called_once_with(self.engine.return_value, self.args.port)
        self.sup.run.assert_not_called()
        self.assertIsNone(control.lease.holder())

    def test_failed_verification_persists_barrier_before_evidence(self):
        self.verify.side_effect = OSError("stop failed")
        write = control.write_json

        def write_after_barrier(path, value):
            marker = control.lease.recovery_required()
            self.assertIsNotNone(marker)
            self.assertIn("stop failed", marker["reason"])
            self.assertIn(self.args.port, marker["ports"])
            return write(path, value)

        with patch.object(control, "write_json", side_effect=write_after_barrier):
            self.assertEqual(control.sr.EXIT_FAILED, self.run_suite())
        self.assertIsNotNone(control.lease.holder())
        self.assertFalse(self.record()["cleanup_ok"])

    def test_missing_receipt_keeps_lease_and_blocks_relaunch(self):
        with patch.object(control, "write_json", side_effect=OSError("disk full")):
            self.assertEqual(control.sr.EXIT_FAILED, self.run_suite())
        self.assertIsNotNone(control.lease.holder())
        self.assertIn("disk full", control.lease.recovery_required()["reason"])

    def test_close_exception_still_checks_engine_and_keeps_lease(self):
        self.sup.close.side_effect = OSError("owned worker check failed")
        self.assertEqual(control.sr.EXIT_FAILED, self.run_suite())
        self.verify.assert_called_once_with(self.engine.return_value, self.args.port)
        self.assertIsNotNone(control.lease.holder())
        self.assertIn("owned worker check failed", control.lease.recovery_required()["reason"])

    def test_abort_and_cancellation_check_cleanup(self):
        for exc, code, status in ((control.sr.SupervisorAbort("memory threshold"), control.sr.EXIT_ABORTED, "aborted"),
                                  (KeyboardInterrupt(), control.EXIT_CANCELLED, "cancelled")):
            with self.subTest(status=status):
                self.sup.run.side_effect = exc
                self.assertEqual(code, self.run_suite())
                self.assertEqual(status, self.record()["status"])
                self.assertTrue(self.record()["cleanup_ok"])
                self.assertIsNone(control.lease.holder())


if __name__ == "__main__":
    unittest.main(verbosity=2)
