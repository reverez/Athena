"""Offline Windows checks for shared ownership and recovery across worktrees."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from hermeslab import lease, ownership, session  # noqa: E402


class InferenceLeaseTests(unittest.TestCase):
    def setUp(self):
        self.scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.scratch)
        env = self.enterContext(patch.dict(os.environ, {"ProgramData": str(self.root / "programdata")}))
        env.pop("HERMESLAB_STATE", None)
        env.pop("ATHENA_LEASE_DIR", None)
        self.canonical = self.root / "canonical"
        self.worktree = self.root / "linked"
        self.git = self.canonical / ".git"
        metadata = self.git / "worktrees" / "linked"
        metadata.mkdir(parents=True)
        self.worktree.mkdir()
        (self.worktree / ".git").write_text(f"gitdir: {metadata}", encoding="utf-8")
        (metadata / "gitdir").write_text(str(self.worktree / ".git"), encoding="utf-8")
        (metadata / "commondir").write_text("../..", encoding="utf-8")
        self.enterContext(patch.object(lease, "ROOT", self.worktree))
        self.quiet = {"engines_fn": lambda: [], "port_free_fn": lambda port: True}

    def test_read_only_inspection_and_legacy_records(self):
        status = lease.inspect()
        self.assertFalse(status["path"].parent.exists())
        legacy = self.canonical / "state" / "lease.json"
        legacy.parent.mkdir()
        legacy.write_text('{"owner":', encoding="utf-8")
        self.assertTrue(lease.inspect()["stale"])
        with self.assertRaises(lease.RecoveryRequired):
            lease.acquire("new")
        self.assertIsNone(lease.clear_stale(**self.quiet))
        self.assertEqual(legacy.read_text(), '{"owner":')
        marker = lease.recovery_path(legacy)
        marker.write_text('{"reason":"legacy cleanup"}', encoding="utf-8")
        self.assertEqual(lease.recovery_required()["reason"], "legacy cleanup")
        with self.assertRaises(RuntimeError):
            lease.clear_recovery(**self.quiet)

    def test_primary_write_failure_persists_fallback_and_ports(self):
        lease.acquire("owner", port=19123)
        original = lease._atomic_write

        def write(path, data):
            if path == lease.recovery_path():
                raise PermissionError("primary denied")
            original(path, data)

        with patch.object(lease, "_atomic_write", side_effect=write):
            marker = lease.require_recovery("cleanup incomplete")
        self.assertTrue(Path(marker["path"]).is_file())
        self.assertEqual(lease.recovery_required()["ports"], [19123])
        with self.assertRaises(RuntimeError):
            lease.clear_recovery(**self.quiet)
        self.assertTrue(lease.release())
        with self.assertRaises(lease.RecoveryRequired):
            lease.acquire("next")
        with self.assertRaises(RuntimeError):
            lease.clear_recovery(engines_fn=lambda: [], port_free_fn=lambda port: port != 19123)
        self.assertIsNotNone(lease.clear_recovery(**self.quiet))
        self.assertIsNone(lease.recovery_required())

    def test_two_windows_processes_share_one_authority(self):
        code = """
import os
from pathlib import Path
from hermeslab import lease
lease.ROOT = Path.cwd()
try:
    record = lease.acquire(os.environ["TEST_PURPOSE"], port=19123)
except lease.LeaseBusy:
    print("refused")
else:
    path = Path(record["origin"]["session_path"])
    path.parent.mkdir(parents=True)
    import json
    path.write_text(json.dumps({"daemon": record["owner"], "port": 19123, "engine_processes": [],
                                "status": "failed", "cleanup_ok": True}), encoding="utf-8")
    print("acquired")
"""
        processes = []
        try:
            for index, cwd in enumerate((self.canonical, self.worktree)):
                env = {**os.environ, "PYTHONPATH": str(REPO), "TEST_PURPOSE": f"session:contender-{index}"}
                processes.append(subprocess.Popen(
                    [sys.executable, "-B", "-c", code], cwd=cwd, env=env, text=True,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                ))
            result = []
            for process in processes:
                out, err = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 0, err)
                result.append(out.strip())
            self.assertCountEqual(result, ["acquired", "refused"])
            self.assertTrue(lease.inspect()["stale"])
            with patch.object(lease, "_atomic_write", side_effect=PermissionError("both denied")):
                with self.assertRaises(lease.RecoveryWriteFailed) as failure:
                    lease.require_recovery("cleanup incomplete")
            self.assertEqual(len(failure.exception.attempted), 2)
            with self.assertRaises(lease.RecoveryRequired):
                lease.acquire("after failed barrier")
            self.assertIsNotNone(lease.clear_stale(**self.quiet))
            self.assertEqual(lease.acquire("after verified clear")["owner"], ownership.me())
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill()
                    process.communicate()

    def write_origin(self, record, *, path=None, **updates):
        source = path or Path(record["origin"]["session_path"])
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(json.dumps({"daemon": record["owner"], "port": 19123, "status": "ready",
                                      "engine_processes": [], **updates}), encoding="utf-8")
        return source

    def stale_session(self):
        owner = {"pid": 999910, "create_time": 1.0, "name": "review-daemon.exe"}
        with patch.object(lease, "ROOT", self.canonical), patch.object(lease, "_owner_state", return_value="holder"):
            return lease.acquire("session:stub", owner=owner, port=19123)

    def test_stale_clear_checks_the_origin_and_non_engine_descendants(self):
        record = self.stale_session()
        child = {"pid": 999911, "create_time": 2.0, "name": "review-gateway.exe"}
        origin = self.write_origin(record, engine_processes=[child])
        self.assertEqual(origin, (self.canonical / "state" / "session.json").resolve())
        local = self.worktree / "state" / "session.json"
        self.write_origin(record, path=local, status="stopped", cleanup_ok=True)
        token = lease.inspect()["recovery_token"]
        with self.assertRaisesRegex(RuntimeError, "surviving processes .*999911"):
            lease.clear_stale(inspected=token, session_path=local, alive_fn=lambda owner: owner == child, **self.quiet)
        self.assertTrue(lease.inspect()["stale"])
        self.assertIsNotNone(lease.clear_stale(inspected=token, session_path=local, alive_fn=lambda owner: False,
                                              **self.quiet))
        self.assertFalse(lease.inspect()["stale"])

    def test_lost_session_recovery_preserves_authoritative_evidence(self):
        record = self.stale_session()
        child = {"pid": 999911, "create_time": 2.0, "name": "review-gateway.exe"}
        origin = self.write_origin(record, engine_processes=[child])
        before = origin.read_bytes()
        with patch.object(session, "SESSION", origin):
            self.assertEqual(session.recover(echo=lambda message: None)["status"], "stopped")
        self.assertEqual(origin.read_bytes(), before)
        self.assertIsNotNone(lease.clear_stale(**self.quiet))

    def test_recover_does_not_overwrite_a_successor(self):
        record = self.stale_session()
        child = {"pid": 999911, "create_time": 2.0, "name": "review-gateway.exe"}
        origin = self.write_origin(record, engine_processes=[child])
        successor = {"daemon": ownership.me(), "port": 19123, "status": "ready"}

        def handoff(records):
            self.assertIsNotNone(lease.clear_stale(**self.quiet))
            lease.acquire("session:successor", port=19123)
            origin.write_text(json.dumps(successor), encoding="utf-8")
            return {"refused": []}

        with patch.object(session, "SESSION", origin), patch.object(ownership, "terminate_owned", handoff):
            self.assertEqual(session.recover(echo=lambda message: None)["status"], "stopped")
        self.assertEqual(json.loads(origin.read_text(encoding="utf-8")), successor)

    def test_absent_or_unverified_origin_blocks_clear(self):
        record = self.stale_session()
        path = Path(record["origin"]["session_path"])
        alternatives = (
            (None, "originating session missing"),
            ({"daemon": {"pid": 34, "create_time": 2.0, "name": "wrong.exe"}}, "mismatched"),
            ({"port": 19124}, "port is unverified"),
            ({"status": "starting"}, "no process or cleanup evidence"),
        )
        for updates, detail in alternatives:
            with self.subTest(updates=updates):
                if updates is not None:
                    self.write_origin(record, **updates)
                with self.assertRaisesRegex(RuntimeError, detail):
                    lease.clear_stale(**self.quiet)
                self.assertTrue(lease.inspect()["stale"])
        path.write_text("{torn", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "originating session missing, unreadable or mismatched"):
            lease.clear_stale(**self.quiet)

    def test_checkout_relative_legacy_session_requires_matching_record(self):
        old = self.canonical / "state" / "lease.json"
        owner = {"pid": 999910, "create_time": 1.0, "name": "review-daemon.exe"}
        record = {"purpose": "session:old", "owner": owner}
        old.parent.mkdir(parents=True)
        old.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "originating session missing"):
            lease.clear_stale(**self.quiet)
        self.write_origin(record, path=old.with_name("session.json"), status="stopped", cleanup_ok=True)
        self.assertIsNotNone(lease.clear_stale(**self.quiet))
        self.assertFalse(old.exists())

    def test_machine_legacy_session_without_origin_stays_blocked(self):
        target = lease.inspect()["path"]
        target.parent.mkdir(parents=True)
        record = {"purpose": "session:old", "owner": {"pid": 999910, "create_time": 1.0, "name": "review-daemon.exe"}}
        target.write_text(json.dumps(record), encoding="utf-8")
        local = self.write_origin(record, path=self.worktree / "state" / "session.json",
                                  status="stopped", cleanup_ok=True)
        with self.assertRaisesRegex(RuntimeError, "unverified originating session"):
            lease.clear_stale(session_path=local, **self.quiet)
        self.assertTrue(target.exists())

    def test_non_session_stale_without_linked_barrier_stays_blocked(self):
        owner = {"pid": 999910, "create_time": 1.0, "name": "review-worker.exe"}
        with patch.object(lease, "_owner_state", return_value="holder"):
            lease.acquire("bench:stub", owner=owner, port=19123)
        with self.assertRaisesRegex(RuntimeError, "no owner-linked recovery evidence"):
            lease.clear_stale(**self.quiet)
        lease.require_recovery("message from a different owner")
        with self.assertRaisesRegex(RuntimeError, "no owner-linked recovery evidence"):
            lease.clear_recovery(**self.quiet)
        self.assertTrue(lease.inspect()["stale"])

    def test_owner_linked_launcher_marker_still_checks_its_descendants(self):
        parent = {"pid": 999910, "create_time": 1.0, "name": "review-worker.exe"}
        child = {"pid": 999911, "create_time": 2.0, "name": "review-gateway.exe"}
        with patch.object(lease, "_owner_state", return_value="holder"), patch.object(ownership, "me", return_value=parent):
            lease.acquire("bench:stub", owner=parent, port=19123)
            lease.require_recovery("cleanup incomplete", processes=[child])
        with self.assertRaisesRegex(RuntimeError, "surviving processes .*999911"):
            lease.clear_recovery(alive_fn=lambda owner: owner == child, **self.quiet)
        self.assertIsNotNone(lease.clear_recovery(alive_fn=lambda owner: False, **self.quiet))
        self.assertFalse(lease.inspect()["stale"])

    def test_acquisition_waits_for_guarded_origin_verification(self):
        record = self.stale_session()
        self.write_origin(record, status="stopped", cleanup_ok=True)
        verifying, proceed, contender = Event(), Event(), Event()

        def engines():
            verifying.set()
            if not proceed.wait(5):
                raise TimeoutError("test did not release recovery verification")
            return []

        def acquire():
            contender.set()
            return lease.acquire("next")

        with ThreadPoolExecutor(2) as pool:
            clear = pool.submit(lease.clear_stale, engines_fn=engines, port_free_fn=lambda _: True)
            try:
                self.assertTrue(verifying.wait(5))
                future = pool.submit(acquire)
                self.assertTrue(contender.wait(5))
                self.assertFalse(future.done())
                self.assertTrue(lease.inspect()["stale"])
            finally:
                proceed.set()
            self.assertEqual(clear.result(5)["owner"], record["owner"])
            self.assertEqual(future.result(5)["owner"], ownership.me())

    def test_incomplete_owner_never_silently_replaced(self):
        target = lease.inspect()["path"]
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps({"owner": {"pid": os.getpid()}}), encoding="utf-8")
        self.assertIsNone(lease.holder())
        with self.assertRaises(lease.RecoveryRequired):
            lease.acquire("next")
        self.assertIsNone(lease.clear_stale(**self.quiet))
        self.assertTrue(target.exists())


if __name__ == "__main__":
    unittest.main()
