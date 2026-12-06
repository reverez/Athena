"""Local, versioned source store for trusted Research Laboratory callers.

No retrieval, inference, candidate execution, or automatic source authenticity claim.
Content is exact UTF-8 bytes supplied by the caller, not necessarily original PDF/HTML.
"""
import hashlib
import re
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path

VERSION = 1
APPLICATION_ID = 0x41544852  # ATHR
MAX_SOURCE_BYTES = 8 * 1024 * 1024
ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
SHA = re.compile(r"[a-f0-9]{64}")
ACCESS = ("quotable", "restricted", "unknown")


class StoreError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise StoreError(message)


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def text(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 4096 and "\x00" not in value


def day(value):
    if value is None:
        return True
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def digest(data):
    return hashlib.sha256(data).hexdigest()


def utf8(data):
    try:
        return data.decode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise StoreError("content or excerpt is not exact UTF-8") from exc


class SourceStore:
    """Append-only API; immutable source revisions, unique excerpt IDs, no external retrieval.

    The trusted caller controls the database location, permissions and retention policy.
    One connection per instance; methods are not intended for concurrent thread use.
    SQLite transactions serialize writes between independent connections.
    """

    def __init__(self, path):
        self._db = sqlite3.connect(str(Path(path)), timeout=5, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA foreign_keys=ON")
            with self._transaction(write=True):
                app = self._db.execute("PRAGMA application_id").fetchone()[0]
                version = self._db.execute("PRAGMA user_version").fetchone()[0]
                objects = {r[0] for r in self._db.execute(
                    "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
                if app == 0 and version == 0 and not objects:
                    self._db.execute("""CREATE TABLE revisions (
                        source_id TEXT NOT NULL, revision_sha256 TEXT NOT NULL,
                        title TEXT NOT NULL, locator TEXT NOT NULL, published TEXT,
                        retrieved TEXT, access TEXT NOT NULL, content BLOB NOT NULL,
                        PRIMARY KEY(source_id, revision_sha256))""")
                    self._db.execute("""CREATE TABLE excerpts (
                        id TEXT PRIMARY KEY NOT NULL, source_id TEXT NOT NULL,
                        revision_sha256 TEXT NOT NULL, start_byte INTEGER NOT NULL,
                        end_byte INTEGER NOT NULL, locator TEXT NOT NULL,
                        excerpt_sha256 TEXT NOT NULL,
                        FOREIGN KEY(source_id, revision_sha256)
                          REFERENCES revisions(source_id, revision_sha256))""")
                    self._db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                    self._db.execute(f"PRAGMA user_version={VERSION}")
                else:
                    require(app == APPLICATION_ID and version == VERSION
                            and objects == {"revisions", "excerpts"},
                            "unrecognized database or unsupported schema version")
        except BaseException:
            self._db.close()
            raise

    def close(self):
        self._db.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    @contextmanager
    def _transaction(self, *, write=False):
        self._db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self._db.execute("COMMIT")
        except BaseException:
            if self._db.in_transaction:
                self._db.execute("ROLLBACK")
            raise

    def put_source(self, source_id, *, title, locator, published=None, retrieved=None,
                   access="unknown", content):
        """Store exact authorized local bytes; return SHA-256 revision ID.

        Metadata changes for the same source+revision are refused, not silently overwritten.
        A changed content revision is a separate row. Caller must obtain storage permission.
        """
        require(matches(ID, source_id), "invalid source ID")
        require(text(title) and text(locator), "invalid title or locator")
        require(day(published) and day(retrieved), "invalid date")
        require(access in ACCESS, "invalid access policy")
        require(type(content) is bytes and 0 < len(content) <= MAX_SOURCE_BYTES,
                "source must be nonempty bytes within local size limit")
        utf8(content)
        revision = digest(content)
        values = (source_id, revision, title, locator, published, retrieved, access, content)
        with self._transaction(write=True):
            old = self._db.execute(
                "SELECT * FROM revisions WHERE source_id=? AND revision_sha256=?",
                (source_id, revision)).fetchone()
            if old is not None:
                require(tuple(old) == values, "immutable revision conflict")
            else:
                self._db.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?,?,?)", values)
        return revision

    def _source(self, source_id, revision):
        require(matches(ID, source_id) and matches(SHA, revision), "invalid source reference")
        row = self._db.execute(
            "SELECT * FROM revisions WHERE source_id=? AND revision_sha256=?",
            (source_id, revision)).fetchone()
        require(row is not None, "unknown source revision")
        require(type(row["content"]) is bytes and 0 < len(row["content"]) <= MAX_SOURCE_BYTES
                and digest(row["content"]) == revision, "source byte digest mismatch")
        require(text(row["title"]) and text(row["locator"]) and day(row["published"])
                and day(row["retrieved"]) and row["access"] in ACCESS, "invalid stored metadata")
        utf8(row["content"])
        return row

    @staticmethod
    def _slice(source, start, end):
        require(type(start) is int and type(end) is int and 0 <= start < end <= len(source),
                "invalid byte range")
        data = source[start:end]
        require(bool(utf8(data).strip()), "empty or whitespace-only excerpt")
        return data

    def put_excerpt(self, excerpt_id, *, source_id, revision, start_byte, end_byte, locator):
        """Register an exact UTF-8 byte range in the pinned source revision."""
        require(matches(ID, excerpt_id) and text(locator), "invalid excerpt ID or locator")
        with self._transaction(write=True):
            source = self._source(source_id, revision)
            data = self._slice(source["content"], start_byte, end_byte)
            excerpt_hash = digest(data)
            values = (excerpt_id, source_id, revision, start_byte, end_byte, locator, excerpt_hash)
            old = self._db.execute("SELECT * FROM excerpts WHERE id=?", (excerpt_id,)).fetchone()
            if old is not None:
                require(tuple(old) == values, "immutable excerpt conflict")
            else:
                self._db.execute("INSERT INTO excerpts VALUES (?,?,?,?,?,?,?)", values)
        return excerpt_hash

    def _verified_excerpt(self, row, source):
        require(matches(ID, row["id"]) and text(row["locator"]), "invalid stored excerpt metadata")
        data = self._slice(source["content"], row["start_byte"], row["end_byte"])
        require(digest(data) == row["excerpt_sha256"], "excerpt byte digest mismatch")
        return data

    def export_evidence(self, selections, *, include_quotable_text=False):
        """Return source/excerpt collections matching athena.research-evidence/1.

        Exactly one revision per logical source per export, to match the current
        evidence schema. By default never export excerpt text. The caller must
        explicitly permit inline text AND revision metadata must be quotable.
        An opaque local_ref is not a file path and is never resolved here.
        """
        require(type(include_quotable_text) is bool, "invalid export permission")
        require(isinstance(selections, (list, tuple)), "invalid selections")
        keys = {}
        for item in selections:
            require(isinstance(item, (list, tuple)) and len(item) == 2, "invalid source selection")
            source_id, revision = item
            require(matches(ID, source_id) and matches(SHA, revision), "invalid source selection")
            require(source_id not in keys, "select exactly one revision per source")
            keys[source_id] = revision
        sources, excerpts = [], []
        with self._transaction():
            for source_id, revision in sorted(keys.items()):
                source = self._source(source_id, revision)
                sources.append({"id": source_id, **{k: source[k] for k in (
                    "title", "locator", "published", "retrieved", "revision_sha256", "access")}})
                rows = self._db.execute(
                    "SELECT * FROM excerpts WHERE source_id=? AND revision_sha256=? ORDER BY id",
                    (source_id, revision)).fetchall()
                for row in rows:
                    data = self._verified_excerpt(row, source)
                    inline = include_quotable_text and source["access"] == "quotable"
                    excerpts.append({"id": row["id"], "source_id": source_id, "source_sha256": revision,
                                     "locator": row["locator"], "text": utf8(data) if inline else None,
                                     "local_ref": None if inline else "source-store:" + row["id"],
                                     "excerpt_sha256": row["excerpt_sha256"]})
        return {"sources": sources, "excerpts": sorted(excerpts, key=lambda r: r["id"])}

    def verify_excerpt(self, excerpt_id):
        """Recheck local source and exact excerpt bytes; no content returned."""
        require(matches(ID, excerpt_id), "invalid excerpt ID")
        with self._transaction():
            row = self._db.execute("SELECT * FROM excerpts WHERE id=?", (excerpt_id,)).fetchone()
            require(row is not None, "unknown excerpt")
            source = self._source(row["source_id"], row["revision_sha256"])
            data = self._verified_excerpt(row, source)
            return {"id": excerpt_id, "source_id": row["source_id"],
                    "source_sha256": row["revision_sha256"], "excerpt_sha256": digest(data),
                    "start_byte": row["start_byte"], "end_byte": row["end_byte"],
                    "status": "local_bytes_verified"}
