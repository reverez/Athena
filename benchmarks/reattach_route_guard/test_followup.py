"""Offline tests: no engine, subprocess, real lease, or real session."""
import copy
import json
import os
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from hermeslab import activity, hermes, lease, ownership


class RouteGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.profile = Path(self.tmp.name) / "profile"
        self.session = {"port": 18080, "model_id": "stub-model", "context": 4096}
        self.expected = ("http://127.0.0.1:18080/v1", "stub-model", 4096)
        with patch.object(hermes, "hermes_python", return_value=Path(self.tmp.name) / "venv" / "Scripts" / "python.exe"), patch.object(hermes.sandbox, "clean_env", side_effect=lambda extra: extra):
            hermes.profile_env(self.profile, self.session, Path(self.tmp.name), 5, interactive=True)
        self.path = self.profile / "config.yaml"
        self.clean = json.loads(self.path.read_text(encoding="utf-8"))

    def check(self, change):
        cfg = copy.deepcopy(self.clean)
        change(cfg)
        self.path.write_text(json.dumps(cfg), encoding="utf-8")
        return hermes.config_drift(self.profile, self.expected)

    def test_generated_profile(self):
        self.assertEqual(hermes.config_drift(self.profile, self.expected), [])
        self.assertEqual(hermes.config_drift(self.profile), [])

    def test_route_values_and_membership(self):
        for mutate in (
            lambda c: c["model"].update(base_url="http://127.0.0.1:18081/v1"),
            lambda c: c["providers"]["athena-local"].update(base_url="https://example.invalid"),
            lambda c: c["model"].update(default="other"),
            lambda c: c["model"].update(context_length=True),
            lambda c: c["auxiliary"]["vision"].update(model="other"),
            lambda c: c["auxiliary"].pop("vision"),
            lambda c: c.update(auxiliary=[]),
            lambda c: c.update(delegation=None),
            lambda c: c["delegation"].update(base_url="https://example.invalid"),
            lambda c: c.update(fallback_model="other"),
            lambda c: c["providers"].pop("athena-local"),
        ):
            with self.subTest(mutate=mutate):
                self.assertTrue(self.check(mutate))

    def test_coherent_wrong_loopback_route(self):
        def change(c):
            c["model"]["base_url"] = "http://127.0.0.1:18081/v1"
            c["providers"]["athena-local"]["base_url"] = c["model"]["base_url"]
            for route in [*c["auxiliary"].values(), c["delegation"]]:
                route["base_url"] = c["model"]["base_url"]
        self.assertTrue(self.check(change))

    def test_no_raw_values_in_report(self):
        secret = "synthetic-sensitive-value"
        result = self.check(lambda c: c["providers"]["athena-local"].update(base_url=secret))
        self.assertTrue(result)
        self.assertNotIn(secret, str(result))

    def test_same_timestamp_drift_is_observed(self):
        reports = []
        root = Mock()
        root.children.return_value = []
        probe = hermes.HermesProgress(self.profile, root, {},
                                     on_drift=reports.append, expected_route=self.expected)
        probe.check_config()
        self.assertEqual(reports, [])
        before = self.path.stat()
        cfg = copy.deepcopy(self.clean)
        cfg["model"]["base_url"] = "http://127.0.0.1:18081/v1"
        self.path.write_text(json.dumps(cfg), encoding="utf-8")
        os.utime(self.path, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(self.path.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertTrue(probe.check_config())
        probe.check_config()
        self.assertEqual(len(reports), 1)

    def test_first_check_observes_drift(self):
        cfg = copy.deepcopy(self.clean)
        cfg["auxiliary"].pop("vision")
        self.path.write_text(json.dumps(cfg), encoding="utf-8")
        reports = []
        probe = hermes.HermesProgress(self.profile, Mock(), {},
                                     on_drift=reports.append, expected_route=self.expected)
        self.assertTrue(probe.check_config())
        self.assertEqual(len(reports), 1)

    def test_yaml_duplicate_keys_and_oversize(self):
        for raw in (b"model: {}\nmodel: {}\n",
                    b"x" * (hermes.MAX_CONFIG_BYTES + 1)):
            self.path.write_bytes(raw)
            self.assertTrue(hermes.config_drift(self.profile, self.expected))
        # Check that a valid YAML rewrite still works when PyYAML is installed.
        import yaml
        self.path.write_text(yaml.safe_dump(self.clean), encoding="utf-8")
        self.assertEqual(hermes.config_drift(self.profile, self.expected), [])

    def test_duplicate_json_and_invalid_utf8(self):
        for raw in (b'{"model": {}, "model": {}}', b'\xff'):
            self.path.write_bytes(raw)
            self.assertTrue(hermes.config_drift(self.profile, self.expected))


class ReattachTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        old = {"status": "ready", "daemon": {"pid": 1}, "receipt_dir": "old", "model_id": "stub"}
        self.new = {"status": "ready", "daemon": {"pid": 2}, "receipt_dir": "new", "model_id": "stub",
                    "port": 18080, "context": 4096}
        self.child = {"pid": 3}
        expected = (hermes.client_base_url(self.new), "stub", 4096)
        self.attach = Mock()
        self.client = activity.Client(old, "interactive", session_now=Mock(),
                                      folder=Path(self.temp.name),
                                      child=self.child, in_request=True, deadline_s=60,
                                      reattach=lambda s: (hermes.client_base_url(s), s["model_id"],
                                                          s["context"]) == expected,
                                      on_attach=self.attach)
        self.client.lost = {"status": "stopped"}

    def try_attach(self, latest, stops=(False, False), wrapper_stops=False,
                   authorized=True, alive=bool, write_error=None, after_write=None):
        self.client.session_now.side_effect = [self.new, latest, after_write or latest]
        with patch.object(self.client._stop, "wait", side_effect=[False, True]), \
             patch.object(self.client._stop, "is_set", return_value=wrapper_stops), \
             patch.object(activity, "client_gate", return_value=nullcontext(True)), \
             patch.object(lease, "owns_session", return_value=authorized), \
             patch.object(ownership, "alive", side_effect=alive), \
             patch.object(activity, "stop_requested", side_effect=stops), \
             patch.object(activity, "_retry_sharing", side_effect=write_error) as write, \
             patch.object(activity, "_remove_record") as remove:
            result = self.client._wait_reattach()
        return result, write, remove

    def test_same_key_changed_route_rejected(self):
        for change in ({"model_id": "other"}, {"port": 18081}, {"context": 8192}, {"status": "stopping"}):
            with self.subTest(change=change):
                result, write, _ = self.try_attach({**self.new, **change})
                self.assertFalse(result)
                write.assert_not_called()
                self.attach.assert_not_called()

    def test_missing_lease_or_reused_process_refuses_registration(self):
        for authority, dead in ((False, None), (True, self.child), (True, self.new["daemon"])):
            with self.subTest(authority=authority, dead=dead):
                result, write, _ = self.try_attach(self.new, authorized=authority,
                                                   alive=lambda owner: owner != dead and bool(owner))
                self.assertFalse(result)
                write.assert_not_called()
                self.attach.assert_not_called()

    def test_failed_write_and_postwrite_session_change_remove_record(self):
        for change in ({"write_error": PermissionError}, {"after_write": {**self.new, "status": "stopping"}}):
            with self.subTest(change=change):
                result, write, remove = self.try_attach(self.new, **change)
                self.assertFalse(result)
                write.assert_called_once()
                remove.assert_called_once_with(self.client.path)
                self.attach.assert_not_called()
                self.assertTrue(self.client.rec["in_request"])

    def test_stop_marker_before_write(self):
        result, write, _ = self.try_attach(self.new, stops=(True,))
        self.assertFalse(result)
        write.assert_not_called()
        self.attach.assert_not_called()

    def test_stop_marker_after_write_removes_record(self):
        result, write, remove = self.try_attach(self.new, stops=(False, True))
        self.assertFalse(result)
        write.assert_called_once()
        remove.assert_called_once_with(self.client.path)
        self.attach.assert_not_called()

    def test_wrapper_stopping(self):
        result, write, _ = self.try_attach(self.new, wrapper_stops=True)
        self.assertFalse(result)
        write.assert_not_called()

    def test_compatible_latest_snapshot_attached(self):
        latest = {**self.new, "reason": "fresh"}
        result, write, _ = self.try_attach(latest)
        self.assertTrue(result)
        write.assert_called_once()
        self.attach.assert_called_once_with(latest)
        self.assertEqual(self.client.key, activity.session_key(latest))
        self.assertFalse(self.client.rec["in_request"])
        self.assertIsNone(self.client.rec["deadline"])


class SessionAuthorityTests(unittest.TestCase):
    def test_only_matching_unblocked_authority_is_accepted(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"ATHENA_LEASE_DIR": temp}):
            owner = ownership.me()
            state = {"model": "stub", "port": 18080, "daemon": owner}
            self.assertFalse(lease.owns_session(state))
            lease.acquire("session:stub", port=18080)
            self.assertTrue(lease.owns_session(state))
            for change in ({"daemon": {**owner, "create_time": owner["create_time"] - 1}},
                           {"port": 18081}, {"model": "other"}):
                with self.subTest(change=change):
                    self.assertFalse(lease.owns_session({**state, **change}))
            lease.recovery_path().write_text('{"reason": "test recovery barrier"}', encoding="utf-8")
            self.assertFalse(lease.owns_session(state))
            lease.recovery_path().unlink()
            (Path(temp) / "lease.json").write_text("{", encoding="utf-8")
            self.assertFalse(lease.owns_session(state))


if __name__ == "__main__":
    unittest.main()
