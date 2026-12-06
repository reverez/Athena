"""Characterization of current interactive progress and session binding.

No Hermes installation, process launch, network or engine required.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from hermeslab import activity, hermes

def child(pid, name, args):
    c = Mock()
    c.pid = pid
    c.name.return_value = name
    c.cmdline.return_value = args
    return c

class TestProgress(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.profile = Path(self.tmp.name)
        self.root = Mock()
        self.root.children.return_value = []
        self.owned = {}
        self.probe = hermes.HermesProgress(self.profile, self.root, self.owned)
        self.identity = patch.object(hermes.ownership, "identity", side_effect=lambda c: {"pid": c.pid})
        self.identity.start()
        self.addCleanup(self.identity.stop)

    def test_idle_and_database_progress(self):
        self.assertFalse(self.probe())
        db = self.profile / "state.db"
        db.write_bytes(b"synthetic")
        os.utime(db, (1000, 1000))
        self.assertTrue(self.probe())
        self.assertFalse(self.probe())

    def test_tool_child_keeps_reporting_progress(self):
        self.root.children.return_value = [child(11, "python.exe", ["python", "run_all.py"])]
        self.assertTrue(self.probe())
        self.assertTrue(self.probe())
        self.assertEqual(self.owned[11], {"pid": 11})
        self.root.children.return_value = []
        self.assertFalse(self.probe())

    def test_hermes_infrastructure_not_activity(self):
        self.root.children.return_value = [
            child(12, "python.exe", ["python", "-m", "hermes_cli.main"]),
            child(13, "conhost.exe", ["conhost.exe"]),
        ]
        self.assertFalse(self.probe())
        self.assertEqual(set(self.owned), {12, 13})

    def test_mixed_infrastructure_and_tool(self):
        self.root.children.return_value = [
            child(12, "python.exe", ["python", "-m", "hermes_cli.main"]),
            child(14, "git.exe", ["git", "status"]),
        ]
        self.assertTrue(self.probe())

    def test_process_enumeration_error_not_progress(self):
        self.root.children.side_effect = hermes.psutil.AccessDenied()
        self.assertFalse(self.probe())

class TestBinding(unittest.TestCase):
    def test_restarted_session_invalidates_old_registration(self):
        daemon = {"pid": 100, "create_time": 10.0, "name": "python.exe"}
        old = {"status": "ready", "daemon": daemon, "receipt_dir": "old", "port": 18080}
        new = {**old, "receipt_dir": "new"}
        now = Mock(return_value=old)
        lost = Mock()
        with tempfile.TemporaryDirectory() as tmp, patch.object(activity.ownership, "me", return_value=daemon):
            c = activity.Client(old, "interactive", session_now=now, folder=Path(tmp), on_lost=lost)
            self.assertTrue(c._session_ok()[0])
            now.return_value = new
            self.assertFalse(c._session_ok()[0])
            with patch.object(c._stop, "wait", return_value=False), patch.object(activity, "_remove_record") as remove:
                c._run()
            remove.assert_called_once_with(c.path)
            lost.assert_called_once_with(new)
            self.assertEqual(c.lost, new)

    def test_attached_tool_signal_vs_missing_registration(self):
        active = {"id": "i", "kind": "interactive", "last_activity": 990}
        self.assertFalse(activity.idle_decision(1000, 60, 900, None, [active])["stop"])
        self.assertTrue(activity.idle_decision(1000, 60, 900, None, [])["stop"])

class TestProfile(unittest.TestCase):
    def test_generated_profile_has_no_configured_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "profile"
            workspace = Path(tmp) / "work"
            endpoint = "http://127.0.0.1:18080/v1"
            session = {"model_id": "stub", "context": 4096}
            with patch.object(hermes, "hermes_python", return_value=Path(tmp) / "a" / "b" / "python.exe"), \
                 patch.object(hermes, "client_base_url", return_value=endpoint), \
                 patch.object(hermes.sandbox, "clean_env", side_effect=lambda extra: extra):
                cmd, env = hermes.profile_env(profile, session, workspace, 5, interactive=True)
            cfg = json.loads((profile / "config.yaml").read_text(encoding="utf-8"))
            self.assertEqual(cfg["fallback_providers"], [])
            self.assertIsNone(cfg["fallback_model"])
            self.assertEqual(cfg["model"]["base_url"], endpoint)
            self.assertEqual(cfg["delegation"]["fallback_providers"], [])
            self.assertFalse(cfg["subagent_auto_approve"])
            for route in cfg["auxiliary"].values():
                self.assertEqual(route["base_url"], endpoint)
                self.assertEqual(route["fallback_chain"], [])
            self.assertEqual(env["OPENAI_BASE_URL"], endpoint)
            self.assertIn(endpoint, cmd)

if __name__ == "__main__":
    unittest.main()
