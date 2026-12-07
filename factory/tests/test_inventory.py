"""Portable actual-filesystem controls for the trusted inventory helper."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from factory import inventory
from factory.inventory import Limits, capture
from factory.scope_audit import Scope, ScopeError, audit


class InventoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "workspace"
        self.root.mkdir()
        self.write("src/app.py", b"old")
        self.write(".hermeslab/spec_check.py", b"checker")
        self.write("tests/test_app.py", b"test")

    def write(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def test_complete_read_only_capture_and_audit(self):
        before = capture(self.root)
        self.assertEqual(before["files"], 3)
        self.assertEqual(before["bytes"], 14)
        self.assertEqual(before["capture_passes"], 2)
        self.assertEqual(before["inventory"]["src/app.py"], hashlib.sha256(b"old").hexdigest())
        self.assertIn(".hermeslab/spec_check.py", before["inventory"])
        self.assertEqual(before, capture(self.root))
        scope = Scope.freeze(["src/app.py"], before["inventory"])
        self.write("src/app.py", b"new")
        self.write(".hermeslab/spec_check.py", b"changed")
        after = capture(self.root)
        result = audit(scope, before["inventory"], after["inventory"])
        self.assertEqual(result["violations"], [".hermeslab/spec_check.py"])
        self.assertEqual(result["candidate_sha256"], after["inventory_sha256"])

    def test_empty_directory_and_empty_file(self):
        (self.root / "empty").mkdir()
        self.write("src/empty.py", b"")
        result = capture(self.root)
        self.assertEqual(result["files"], 4)
        self.assertEqual(result["inventory"]["src/empty.py"], hashlib.sha256(b"").hexdigest())
        self.assertNotIn("empty", result["inventory"])

    def test_limits_fail_closed(self):
        for limits in (Limits(max_files=2), Limits(max_file_bytes=3),
                       Limits(max_total_bytes=10), Limits(max_entries=2),
                       Limits(max_files=True), Limits(max_total_bytes=0)):
            with self.subTest(limits=limits), self.assertRaises(ScopeError):
                capture(self.root, limits=limits)
        self.assertEqual(capture(self.root)["files"], 3)

    def test_missing_or_non_directory_root(self):
        for path in (self.root / "missing", self.root / "src/app.py"):
            with self.assertRaises(ScopeError):
                capture(path)

    def test_hard_link_refused(self):
        try:
            os.link(self.root / "src/app.py", self.root / "alias.py")
        except OSError as exc:
            self.skipTest("hard link creation unavailable: " + str(exc))
        with self.assertRaisesRegex(ScopeError, "hard link"):
            capture(self.root)

    def test_symlink_or_reparse_refused(self):
        # Windows runners may not grant symlink creation. The mocked reparse
        # attribute control below remains mandatory even if this skips.
        try:
            (self.root / "alias.py").symlink_to(self.root / "src/app.py")
        except (OSError, NotImplementedError) as exc:
            self.skipTest("symlink creation unavailable: " + str(exc))
        with self.assertRaisesRegex(ScopeError, "link or reparse"):
            capture(self.root)

    def test_reparse_attribute_control(self):
        from types import SimpleNamespace
        import stat
        fake = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=inventory.REPARSE)
        self.assertFalse(inventory.plain(fake))
        fake.st_file_attributes = 0
        self.assertTrue(inventory.plain(fake))

    def test_windows_path_and_handle_metadata_views(self):
        from types import SimpleNamespace
        import stat
        attrs = dict(st_dev=1, st_ino=42, st_mode=stat.S_IFREG | 0o666,
                     st_nlink=1, st_size=3, st_mtime_ns=10, st_ctime_ns=20,
                     st_file_attributes=0)
        path_stat = SimpleNamespace(**attrs)
        handle_stat = SimpleNamespace(**{**attrs, "st_mtime_ns": 11,
                                        "st_file_attributes": 32})
        with patch.object(inventory.os, "name", "nt"):
            self.assertTrue(inventory.same_file(path_stat, handle_stat))
            self.assertNotEqual(inventory.identity(path_stat), inventory.identity(handle_stat))
            for changes in ({"st_dev": 2}, {"st_ino": 43}, {"st_size": 4},
                            {"st_nlink": 2}, {"st_file_attributes": inventory.REPARSE},
                            {"st_mode": stat.S_IFDIR}):
                changed = SimpleNamespace(**{**attrs, **changes})
                self.assertFalse(inventory.same_file(path_stat, changed), changes)

    def test_detected_between_pass_mutation(self):
        original = inventory.capture_once
        calls = 0

        def changing(root, limits):
            nonlocal calls
            result = original(root, limits)
            calls += 1
            if calls == 1:
                self.write("src/app.py", b"new")
            return result

        with patch.object(inventory, "capture_once", side_effect=changing):
            with self.assertRaisesRegex(ScopeError, "between capture passes"):
                capture(self.root)

    def test_unsupported_name_refused_even_for_empty_directory(self):
        (self.root / "with space").mkdir()
        with self.assertRaises(ScopeError):
            capture(self.root)

    def test_unreadable_file_refuses_complete_inventory(self):
        with patch.object(inventory.os, "open", side_effect=PermissionError("test denial")):
            with self.assertRaisesRegex(ScopeError, "could not be captured completely"):
                capture(self.root)


class StreamTests(unittest.TestCase):
    def test_named_streams_on_files_and_directories_are_refused(self):
        import os
        import tempfile
        from factory.inventory import capture, extra_streams
        from factory.scope_audit import ScopeError
        if os.name != "nt":
            self.skipTest("NTFS named streams")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            (root / "sub").mkdir(parents=True)
            (root / "sub" / "a.txt").write_bytes(b"a")
            self.assertEqual(capture(root)["files"], 1)
            with open(str(root / "sub" / "a.txt") + ":hidden", "wb") as s:
                s.write(b"x")
            self.assertEqual(extra_streams(root / "sub" / "a.txt"), [":hidden:$DATA"])
            with self.assertRaisesRegex(ScopeError, "alternate data stream"):
                capture(root)
            os.remove(str(root / "sub" / "a.txt") + ":hidden")
            with open(str(root / "sub") + ":dirhidden", "wb") as s:
                s.write(b"x")
            with self.assertRaisesRegex(ScopeError, "alternate data stream"):
                capture(root)


if __name__ == "__main__":
    unittest.main()
