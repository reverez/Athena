"""Offline tests against actual temporary SQLite databases."""
from contextlib import closing
import hashlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hermeslab.research.source_store import SourceStore, StoreError


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "sources.sqlite3"
        self.content = "Start: caf\u00e9 \u2014 evidence.\n".encode("utf-8")
        self.excerpt = "caf\u00e9 \u2014 evidence".encode("utf-8")
        self.start = self.content.index(self.excerpt)
        self.end = self.start + len(self.excerpt)

    def put(self, db, source_id="s1", content=None, **overrides):
        values = {"title": "Synthetic source", "locator": "fixture:source", "published": None,
                  "retrieved": "2026-12-06", "access": "quotable",
                  "content": self.content if content is None else content}
        values.update(overrides)
        return db.put_source(source_id, **values)

    def excerpt_row(self, db, rev, excerpt_id="e1", source_id="s1", **overrides):
        values = {"source_id": source_id, "revision": rev, "start_byte": self.start,
                  "end_byte": self.end, "locator": "fixture section 1"}
        values.update(overrides)
        return db.put_excerpt(excerpt_id, **values)

    def test_persist_reopen_and_exact_bytes(self):
        with SourceStore(self.path) as db:
            rev = self.put(db)
            eh = self.excerpt_row(db, rev)
            self.assertEqual(rev, hashlib.sha256(self.content).hexdigest())
            self.assertEqual(eh, hashlib.sha256(self.excerpt).hexdigest())
        with SourceStore(self.path) as db:
            v = db.verify_excerpt("e1")
            self.assertEqual(v, {"id": "e1", "source_id": "s1", "source_sha256": rev,
                                "excerpt_sha256": eh, "start_byte": self.start,
                                "end_byte": self.end, "status": "local_bytes_verified"})
            self.assertNotIn("text", v)
            export = db.export_evidence([("s1", rev)], include_quotable_text=True)
            self.assertEqual(export["excerpts"][0]["text"], self.excerpt.decode())

    def test_conservative_export_and_exact_fields(self):
        with SourceStore(self.path) as db:
            s1 = self.put(db)
            s2 = self.put(db, "s2", access="restricted")
            s3 = self.put(db, "s3", access="unknown")
            self.excerpt_row(db, s1, "e1")
            self.excerpt_row(db, s2, "e2", "s2")
            self.excerpt_row(db, s3, "e3", "s3")
            selection = [("s3", s3), ("s1", s1), ("s2", s2)]
            default = db.export_evidence(selection)
            self.assertTrue(all(x["text"] is None for x in default["excerpts"]))
            self.assertEqual(default, db.export_evidence(list(reversed(selection))))
            explicit = db.export_evidence(selection, include_quotable_text=True)
            self.assertEqual(explicit["excerpts"][0]["text"], self.excerpt.decode())
            for row in explicit["excerpts"][1:]:
                self.assertIsNone(row["text"])
                self.assertEqual(row["local_ref"], "source-store:" + row["id"])
            self.assertEqual(set(explicit["sources"][0]), {"id", "title", "locator", "published",
                             "retrieved", "revision_sha256", "access"})
            self.assertEqual(set(explicit["excerpts"][0]), {"id", "source_id", "source_sha256",
                             "locator", "text", "local_ref", "excerpt_sha256"})

    def test_revision_immutability_and_multiple_versions(self):
        with SourceStore(self.path) as db:
            r1 = self.put(db)
            self.assertEqual(self.put(db), r1)
            self.assertEqual(self.excerpt_row(db, r1), self.excerpt_row(db, r1))
            with self.assertRaisesRegex(StoreError, "immutable revision"):
                self.put(db, title="changed")
            with self.assertRaisesRegex(StoreError, "immutable excerpt"):
                self.excerpt_row(db, r1, locator="different")
            r2 = self.put(db, content=self.content + b"updated")
            self.assertNotEqual(r1, r2)
            self.excerpt_row(db, r2, "e2")
            with self.assertRaisesRegex(StoreError, "one revision"):
                db.export_evidence([("s1", r1), ("s1", r2)])
            self.assertEqual([r["id"] for r in db.export_evidence([("s1", r1)])["excerpts"]], ["e1"])
            self.assertEqual([r["id"] for r in db.export_evidence([("s1", r2)])["excerpts"]], ["e2"])

    def test_reject_invalid_range_or_source_and_recover(self):
        with SourceStore(self.path) as db:
            rev = self.put(db)
            for start, end in ((-1, 3), (4, 4), (0, 999), (True, 3),
                               (self.content.index("\u00e9".encode("utf-8")) + 1, self.end)):
                with self.subTest(start=start, end=end), self.assertRaises(StoreError):
                    self.excerpt_row(db, rev, start_byte=start, end_byte=end)
            with self.assertRaisesRegex(StoreError, "unknown source"):
                self.excerpt_row(db, "0"*64)
            self.excerpt_row(db, rev)
            self.assertEqual(db.verify_excerpt("e1")["status"], "local_bytes_verified")

    def test_bad_metadata_and_invalid_content(self):
        with SourceStore(self.path) as db:
            for kwargs in ({"title": ""}, {"locator": " "}, {"published": "2026-02-30"},
                           {"access": "public"}, {"content": b"\xff"}, {"content": b""}):
                with self.subTest(kwargs=kwargs), self.assertRaises(StoreError):
                    self.put(db, **kwargs)
            with self.assertRaises(StoreError):
                self.put(db, "../bad")
            self.put(db)

    def test_source_corruption_detected_on_read(self):
        with SourceStore(self.path) as db:
            rev = self.put(db)
            self.excerpt_row(db, rev)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE revisions SET content=? WHERE source_id=?", (b"tampered", "s1"))
        with SourceStore(self.path) as db:
            with self.assertRaisesRegex(StoreError, "source byte digest mismatch"):
                db.verify_excerpt("e1")
            with self.assertRaises(StoreError):
                db.export_evidence([("s1", rev)])

    def test_excerpt_corruption_detected_on_read(self):
        with SourceStore(self.path) as db:
            rev = self.put(db)
            self.excerpt_row(db, rev)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE excerpts SET excerpt_sha256=? WHERE id=?", ("0"*64, "e1"))
        with SourceStore(self.path) as db:
            with self.assertRaisesRegex(StoreError, "excerpt byte digest mismatch"):
                db.verify_excerpt("e1")

    def test_unknown_database_and_version_refused(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("CREATE TABLE unrelated (x TEXT)")
        with self.assertRaisesRegex(StoreError, "unrecognized database"):
            SourceStore(self.path)
        other = Path(self.tmp.name) / "other.sqlite3"
        with SourceStore(other):
            pass
        with closing(sqlite3.connect(other)) as conn, conn:
            conn.execute("PRAGMA user_version=99")
        with self.assertRaisesRegex(StoreError, "unsupported schema"):
            SourceStore(other)

    def test_two_connections_consistent_and_rollback(self):
        with SourceStore(self.path) as a, SourceStore(self.path) as b:
            rev = self.put(a)
            self.assertEqual(self.put(b), rev)
            with self.assertRaises(StoreError):
                self.put(b, title="conflicting")
            self.excerpt_row(b, rev)
            self.assertEqual(a.verify_excerpt("e1")["status"], "local_bytes_verified")


if __name__ == "__main__":
    unittest.main()
