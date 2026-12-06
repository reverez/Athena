"""Offline Windows checks for shared ownership and recovery across worktrees."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from hermeslab import lease, ownership  # noqa: E402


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
    lease.acquire(os.environ["TEST_PURPOSE"], port=19123)
except lease.LeaseBusy:
    print("refused")
else:
    print("acquired")
"""
        processes = []
        try:
            for index, cwd in enumerate((self.canonical, self.worktree)):
                env = {**os.environ, "PYTHONPATH": str(REPO), "TEST_PURPOSE": f"contender-{index}"}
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
