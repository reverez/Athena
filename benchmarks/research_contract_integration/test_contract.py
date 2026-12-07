"""Cross-PR tests against exact, independently checked-out implementation files."""
import copy
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import closing
import sqlite3

ROOT = Path(__file__).resolve().parents[2]


def load_module(name, relative_path, env_name):
    root = Path(os.environ.get(env_name, str(ROOT))).resolve()
    path = root / relative_path
    if not path.is_file():
        raise RuntimeError(f"Missing {path}; see README for integration checkout instructions")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


store = load_module("contract_source_store", "hermeslab/research/source_store.py",
                    "ATHENA_STORE_ROOT")
evidence = load_module("contract_evidence", "benchmarks/research_foundation/evidence.py",
                       "ATHENA_EVIDENCE_ROOT")


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "synthetic.sqlite3"
        self.content = "Prefix: café evidence; tail.\n".encode("utf-8")
        self.needle = "café evidence".encode("utf-8")
        self.start = self.content.index(self.needle)

    def populate(self, db, source_id="s1", excerpt_id="e1", access="quotable", **kw):
        metadata = dict(title="Synthetic source", locator="fixture:local",
                        published=None, retrieved="2026-12-06", access=access,
                        content=self.content)
        metadata.update(kw)
        rev = db.put_source(source_id, **metadata)
        db.put_excerpt(excerpt_id, source_id=source_id, revision=rev,
                       start_byte=self.start, end_byte=self.start+len(self.needle),
                       locator="synthetic paragraph 1")
        return rev

    def bundle(self, export):
        return {"schema": evidence.SCHEMA, **export,
                "observations": [],
                "claims": [{"id": "c1", "text": "Synthetic literature statement",
                            "kind": "literature", "supports": ["excerpt:e1"],
                            "contradicts": [], "uncertainty": "Not independently reviewed"}],
                "reports": [{"id": "r1", "claim_ids": ["c1"],
                             "limitations": "Synthetic bytes, not an authentic publication"}]}

    def check_valid(self, bundle):
        result = evidence.validate(bundle)
        self.assertEqual(result["errors"], [])
        self.assertEqual(evidence.render_summary(bundle)["status"], "review_required")
        return result["unresolved"]

    def test_default_export_to_actual_validator_and_summary(self):
        with store.SourceStore(self.path) as db:
            rev = self.populate(db)
            receipt = db.verify_excerpt("e1")
            bundle = self.bundle(db.export_evidence([("s1", rev)]))
        self.assertEqual(receipt["excerpt_sha256"], bundle["excerpts"][0]["excerpt_sha256"])
        self.assertIsNone(bundle["excerpts"][0]["text"])
        unresolved = self.check_valid(bundle)
        self.assertTrue(any("publication date unknown" in x for x in unresolved))
        self.assertTrue(any("source revision/authenticity" in x for x in unresolved))
        self.assertTrue(any("local excerpt content not verified" in x for x in unresolved))
        self.assertTrue(any("semantic support" in x for x in unresolved))
        summary = evidence.render_summary(bundle)
        self.assertNotIn(self.needle.decode(), str(summary))

    def test_explicit_inline_utf8_and_restricted_policy(self):
        with store.SourceStore(self.path) as db:
            a = self.populate(db)
            b = self.populate(db, "s2", "e2", "restricted")
            c = self.populate(db, "s3", "e3", "unknown")
            selected = [("s3", c), ("s2", b), ("s1", a)]
            export = db.export_evidence(selected, include_quotable_text=True)
            self.assertEqual(export, db.export_evidence(list(reversed(selected)),
                                                        include_quotable_text=True))
        self.assertEqual(export["excerpts"][0]["text"], self.needle.decode())
        for row in export["excerpts"][1:]:
            self.assertIsNone(row["text"])
        bundle = self.bundle(export)
        self.check_valid(bundle)
        forged = copy.deepcopy(bundle)
        row = forged["excerpts"][1]
        row["text"], row["local_ref"] = self.needle.decode(), None
        self.assertTrue(any("inline excerpt not authorized" in x
                            for x in evidence.validate(forged)["errors"]))

    def test_revision_missing_and_inline_tamper_controls(self):
        with store.SourceStore(self.path) as db:
            rev = self.populate(db)
            bundle = self.bundle(db.export_evidence([("s1", rev)], include_quotable_text=True))
        self.check_valid(bundle)
        for mutation, expected in (
            (lambda x: x["sources"].clear(), "unknown source"),
            (lambda x: x["sources"][0].update(revision_sha256="0"*64), "source revision mismatch"),
            (lambda x: x["excerpts"][0].update(text="tampered"), "inline excerpt digest mismatch"),
            (lambda x: x["excerpts"].clear(), "dangling reference"),
        ):
            with self.subTest(expected=expected):
                forged = copy.deepcopy(bundle)
                mutation(forged)
                self.assertTrue(any(expected in e for e in evidence.validate(forged)["errors"]))
                with self.assertRaises(ValueError):
                    evidence.render_summary(forged)

    def test_actual_database_corruption_blocks_export(self):
        with store.SourceStore(self.path) as db:
            rev = self.populate(db)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE revisions SET content=? WHERE source_id=?", (b"corrupt", "s1"))
        with store.SourceStore(self.path) as db:
            with self.assertRaises(store.StoreError):
                db.export_evidence([("s1", rev)])
            with self.assertRaises(store.StoreError):
                db.verify_excerpt("e1")

    def test_local_ref_remains_unverified_even_if_opaque_id_changed(self):
        with store.SourceStore(self.path) as db:
            rev = self.populate(db)
            bundle = self.bundle(db.export_evidence([("s1", rev)]))
        bundle["excerpts"][0]["local_ref"] = "source-store:unrelated"
        unresolved = self.check_valid(bundle)
        # Structural validation cannot independently resolve the local reference.
        # The future trusted bridge must compare id, revision, and digest.
        self.assertTrue(any("local excerpt content not verified" in x for x in unresolved))

    def test_external_observation_is_not_receipt_acceptance(self):
        with store.SourceStore(self.path) as db:
            rev = self.populate(db)
            bundle = self.bundle(db.export_evidence([("s1", rev)]))
        bundle["observations"].append({"id": "o1", "run_id": "synthetic-run",
            "receipt_sha256": "a"*64, "metric": "synthetic", "value": 1,
            "unit": "count", "seed": 17})
        bundle["claims"].append({"id": "c2", "text": "Synthetic observation",
            "kind": "observation", "supports": ["observation:o1"],
            "contradicts": [], "uncertainty": "No receipt was supplied"})
        bundle["reports"][0]["claim_ids"].append("c2")
        unresolved = self.check_valid(bundle)
        self.assertTrue(any("external receipt not independently verified" in x for x in unresolved))
        # Record the existing schema limitation for deterministic R02 studies.
        bundle["observations"][0]["seed"] = None
        self.assertTrue(any("seed must be an integer" in x for x in evidence.validate(bundle)["errors"]))


if __name__ == "__main__":
    unittest.main()
