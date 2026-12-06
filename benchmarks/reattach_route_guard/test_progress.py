"""Offline semantic activity regressions using the installed Hermes schema shape."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from hermeslab import activity, hermes, ownership


SCHEMA = """
CREATE TABLE sessions (
    id TEXT PRIMARY KEY, parent_session_id TEXT, end_reason TEXT, last_activity_at REAL,
    source TEXT DEFAULT 'local', model_config TEXT
);
CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT,
    active INTEGER DEFAULT 1, compacted INTEGER DEFAULT 0, _compressed_summary INTEGER DEFAULT 0
);
CREATE INDEX idx_messages_session_id ON messages(session_id, id);
CREATE TABLE session_turn_leases (conversation_id TEXT PRIMARY KEY, holder TEXT, acquired_at REAL, expires_at REAL);
INSERT INTO sessions(id) VALUES ('current'), ('other');
"""


class SemanticProgressTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profile = Path(tmp.name)
        self.db = sqlite3.connect(self.profile / "state.db")
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)
        self.owner = ownership.me()
        self.root = Mock()
        self.root.children.return_value = []
        self.on_unavailable = Mock()
        (self.profile / "runtime").mkdir()
        self.registry = self.profile / "runtime" / "active_sessions.json"
        self.bind("current")
        self.probe = hermes.HermesProgress(self.profile, self.root, {self.owner["pid"]: self.owner},
                                           on_progress_unavailable=self.on_unavailable)

    def bind(self, session_id, *, pid=None, created=None):
        entry = {"session_id": session_id, "surface": "cli", "pid": pid or self.owner["pid"],
                 "process_start_time": created or self.owner["create_time"]}
        self.registry.write_text(json.dumps({"entries": [entry]}), encoding="utf-8")

    def message(self, session_id="current", role="user", **attributes):
        fields = {"session_id": session_id, "role": role, "content": "fixture content", **attributes}
        with self.db:
            self.db.execute(
                f"INSERT INTO messages({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)})",
                tuple(fields.values()),
            )

    def turn(self, acquired, expires, *, conversation="current", owner_pid=None):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO session_turn_leases VALUES(?,?,?,?)",
                            (conversation, f"pid={owner_pid or self.owner['pid']}:turn=test", acquired, expires))

    def test_wal_heartbeat_every_minute_does_not_prevent_idle_shutdown(self):
        self.message()
        self.assertFalse(self.probe.conversation_running())  # baseline existing history
        wal = self.profile / "state.db-wal"
        initial_mtime = wal.stat().st_mtime
        last_activity = 0.001
        for elapsed in (30, 60, 90, 120, 121):
            if elapsed % 60 == 0:
                with self.db:
                    self.db.execute("UPDATE sessions SET last_activity_at = ? WHERE id = 'current'", (elapsed,))
                # Advance the legacy mtime signal deterministically under virtual time.
                os.utime(wal, (initial_mtime + elapsed, initial_mtime + elapsed))
            if self.probe.conversation_running():
                last_activity = elapsed
            decision = activity.idle_decision(elapsed, 120, clients=[{"last_activity": last_activity}])
            self.assertEqual(decision["stop"], elapsed == 121)
        self.assertEqual(last_activity, 0.001)
        self.assertGreater(wal.stat().st_mtime, initial_mtime)
        self.on_unavailable.assert_not_called()

    def test_only_new_active_conversation_messages_count(self):
        self.assertFalse(self.probe.conversation_running())
        self.message("other")
        self.message(role="system")
        self.message(active=0)
        self.message(compacted=1)
        self.message(_compressed_summary=1)
        self.assertFalse(self.probe.conversation_running())
        for role in ("user", "assistant", "tool"):
            with self.subTest(role=role):
                self.message(role=role)
                self.assertTrue(self.probe.conversation_running())
                self.assertFalse(self.probe.conversation_running())

    def test_resumed_and_replaced_conversation_baseline(self):
        self.message("current")
        self.message("other")
        self.assertFalse(self.probe.conversation_running())
        self.bind("other")
        self.assertFalse(self.probe.conversation_running())
        self.message("current")
        self.assertFalse(self.probe.conversation_running())
        self.message("other")
        self.assertTrue(self.probe.conversation_running())
        self.message("other")
        self.probe.reset_progress()
        self.assertFalse(self.probe.conversation_running())

    def test_stale_process_identity_refuses_conversation_progress(self):
        self.bind("current", created=self.owner["create_time"] - 1)
        self.assertFalse(self.probe.conversation_running())
        self.message()
        self.assertFalse(self.probe.conversation_running())
        self.on_unavailable.assert_called_once()

    def test_locked_or_missing_metadata_does_not_count_as_progress(self):
        self.db.execute("PRAGMA journal_mode = DELETE")
        self.db.execute("BEGIN EXCLUSIVE")
        try:
            started = time.monotonic()
            self.assertFalse(self.probe.conversation_running())
            self.assertLess(time.monotonic() - started, 1.0)
            self.assertFalse(self.probe.conversation_running())
            self.assertFalse(self.probe.conversation_running())
            self.on_unavailable.assert_called_once()
        finally:
            self.db.rollback()
        self.assertFalse(self.probe.conversation_running())  # recovery baselines existing rows
        with self.db:
            self.db.execute("DROP TABLE messages")
        self.assertFalse(self.probe.conversation_running())
        self.assertFalse(self.probe.conversation_running())
        self.assertEqual(self.on_unavailable.call_count, 2)

    def test_live_turn_protects_prefill_without_engine_io_but_expires(self):
        started = time.time() + 1
        with patch("hermeslab.hermes.time.time", return_value=started + 130):
            self.turn(started, started + 300, conversation="other")
            self.turn(started, started + 300, owner_pid=self.owner["pid"] + 10)
            self.assertFalse(self.probe.conversation_running())
            self.turn(started, started + 300)
            self.assertTrue(self.probe.conversation_running())
        with patch("hermeslab.hermes.time.time", return_value=started + 301):
            self.assertFalse(self.probe.conversation_running())
            self.turn(started, started + hermes._ACTIVITY_TURN_MAX_S + 120)
        with patch("hermeslab.hermes.time.time", return_value=started + hermes._ACTIVITY_TURN_MAX_S + 1):
            self.assertFalse(self.probe.conversation_running())

    def test_pre_restart_turn_does_not_keep_the_new_session_busy(self):
        started = time.time() + 1
        self.turn(started, started + 120)
        with patch("hermeslab.hermes.time.time", return_value=started + 5):
            self.assertTrue(self.probe.conversation_running())
            self.probe.reset_progress()
            self.assertFalse(self.probe.conversation_running())
        with patch("hermeslab.hermes.time.time", return_value=started + 10):
            self.turn(started + 9, started + 120)
            self.assertTrue(self.probe.conversation_running())

    def test_turn_lease_follows_compression_but_not_explicit_fork(self):
        with self.db:
            self.db.execute("UPDATE sessions SET end_reason = 'compression' WHERE id = 'other'")
            self.db.execute("UPDATE sessions SET parent_session_id = 'other' WHERE id = 'current'")
        started = time.time() + 1
        self.turn(started, started + 120, conversation="other")
        with patch("hermeslab.hermes.time.time", return_value=started + 5):
            self.assertTrue(self.probe.conversation_running())
            with self.db:
                self.db.execute("UPDATE sessions SET model_config = ? WHERE id = 'current'",
                                (json.dumps({"_branched_from": "other"}),))
            self.assertFalse(self.probe.conversation_running())

    def test_140_second_tool_keeps_session_active_even_without_database(self):
        child = Mock(pid=12345)
        child.name.return_value = "powershell.exe"
        child.cmdline.return_value = ["powershell.exe", "-Command", "Start-Sleep -Seconds 140"]
        child.create_time.return_value = time.time()
        self.root.children.return_value = [child]
        self.registry.unlink()
        last_activity = 0
        for elapsed in (30, 60, 90, 120, 139):
            if self.probe():
                last_activity = elapsed
            self.assertFalse(activity.idle_decision(elapsed, 120, activity_mtime=last_activity)["stop"])
        self.assertEqual(last_activity, 139)
        self.root.children.return_value = []
        self.assertFalse(self.probe())
        self.assertTrue(activity.idle_decision(260, 120, activity_mtime=last_activity)["stop"])
