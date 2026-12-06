"""End-to-end source store, evidence validator and review packet integration."""
import hashlib
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hermeslab.research.evidence import validate
from hermeslab.research.review_packet import prepare_review, packet_digest, ReviewPacketError
from hermeslab.research.source_store import SourceStore, StoreError


class PipelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "research.sqlite3"
        self.store = SourceStore(self.path)
        self.addCleanup(self.store.close)
        self.selections = []
        for sid, eid, content, access in (
            ("positive", "e-positive", b"Fixture: method A improves accuracy.", "quotable"),
            ("negative", "e-negative", b"Fixture: method A does not improve accuracy.", "restricted"),
        ):
            rev = self.store.put_source(sid, title="Synthetic " + sid, locator="fixture:" + sid,
                                        access=access, content=content)
            self.store.put_excerpt(eid, source_id=sid, revision=rev, start_byte=0,
                                   end_byte=len(content), locator="section 1")
            self.selections.append((sid, rev))
        self.claims = [
            {"id": "c1", "text": "Method A improves accuracy.", "kind": "literature",
             "supports": ["excerpt:e-positive"], "contradicts": ["excerpt:e-negative"],
             "uncertainty": "Conflicting synthetic sources."},
            {"id": "c2", "text": "Method B might work.", "kind": "hypothesis",
             "supports": [], "contradicts": [], "uncertainty": "Not tested."},
        ]
        self.reports = [{"id": "r1", "claim_ids": ["c1", "c2"], "limitations": "Synthetic evidence only."}]

    def prepare(self, **overrides):
        args = {"selections": self.selections, "claims": self.claims, "reports": self.reports}
        args.update(overrides)
        return prepare_review(self.store, **args)

    def test_integrated_default_export_and_review_obligations(self):
        result = self.prepare()
        bundle, summary = result["bundle"], result["summary"]
        self.assertEqual(validate(bundle)["errors"], [])
        self.assertTrue(all(x["text"] is None for x in bundle["excerpts"]))
        self.assertEqual(summary["bundle_sha256"], packet_digest(bundle))
        self.assertEqual(result["packet_sha256"], packet_digest({"bundle": bundle, "summary": summary}))
        self.assertEqual(summary["status"], "review_required")
        self.assertEqual(summary["local_store_verification"]["status"], "local_bytes_verified")
        self.assertEqual(len(summary["local_store_verification"]["excerpts"]), 2)
        for expected in ("contradictory evidence", "hypothesis remains unverified",
                         "source revision/authenticity not independently verified"):
            self.assertTrue(any(expected in x for x in summary["unresolved"]), expected)

    def test_explicit_quote_export_never_leaks_restricted_text(self):
        result = self.prepare(include_quotable_text=True)
        excerpts = {x["id"]: x for x in result["bundle"]["excerpts"]}
        self.assertIsNone(excerpts["e-negative"]["text"])
        self.assertEqual(excerpts["e-negative"]["local_ref"], "source-store:e-negative")
        self.assertIn("improves accuracy", excerpts["e-positive"]["text"])
        self.assertNotIn("Fixture:", str(result["summary"]))

    def test_missing_evidence_or_report_ref_rejected(self):
        with self.assertRaisesRegex(ReviewPacketError, "structural validation"):
            self.prepare(selections=self.selections[:1])
        with self.assertRaises(ReviewPacketError):
            self.prepare(reports=[dict(self.reports[0], claim_ids=["unknown"])])

    def test_digest_binding_and_no_alias(self):
        result = self.prepare()
        original_hash = result["summary"]["bundle_sha256"]
        self.assertEqual(result, self.prepare(selections=list(reversed(self.selections))))
        self.claims[0]["text"] = "Changed after preparation"
        self.assertNotEqual(result["bundle"]["claims"][0]["text"], self.claims[0]["text"])
        self.assertNotEqual(original_hash, self.prepare()["summary"]["bundle_sha256"])
        result["bundle"]["claims"][0]["text"] = "Tampered"
        self.assertNotEqual(original_hash, packet_digest(result["bundle"]))

    def test_verification_summary_bound_to_packet_digest(self):
        result = self.prepare()
        payload = {k: result[k] for k in ("bundle", "summary")}
        expected = result["packet_sha256"]
        self.assertEqual(expected, packet_digest(payload))
        result["summary"]["local_store_verification"]["status"] = "tampered"
        self.assertNotEqual(expected, packet_digest(payload))
        self.assertEqual(result["summary"]["bundle_sha256"], packet_digest(result["bundle"]))
        result = self.prepare()
        result["summary"]["local_store_verification"]["excerpts"].clear()
        self.assertNotEqual(result["packet_sha256"], packet_digest({k: result[k] for k in ("bundle", "summary")}))

    def test_local_corruption_blocks_packet(self):
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute("UPDATE revisions SET content=? WHERE source_id=?",
                      (b"changed bytes", "positive"))
        with self.assertRaisesRegex(StoreError, "source byte digest mismatch"):
            self.prepare()

    def test_external_observation_remains_unverified(self):
        observations = [{"id": "o1", "run_id": "synthetic", "receipt_sha256": hashlib.sha256(b"receipt").hexdigest(),
                         "metric": "accuracy", "value": 1, "unit": "ratio", "seed": 1}]
        claims = self.claims + [{"id": "c3", "text": "Fixture observed a result.", "kind": "observation",
                                "supports": ["observation:o1"], "contradicts": [], "uncertainty": "Unverified."}]
        result = self.prepare(claims=claims, observations=observations)
        self.assertTrue(any("external receipt not independently verified" in x for x in result["summary"]["unresolved"]))
        self.assertEqual(result["summary"]["status"], "review_required")

    def test_empty_or_malformed_collections_refused(self):
        for kwargs in ({"claims": []}, {"reports": []}, {"observations": {}}, {"claims": "bad"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ReviewPacketError):
                self.prepare(**kwargs)


if __name__ == "__main__":
    unittest.main()
