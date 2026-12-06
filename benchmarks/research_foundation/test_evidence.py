"""Independent synthetic controls for the research evidence prototype.

Run: python -B -m unittest discover -s benchmarks/research_foundation -p "test_*.py"
"""
import copy
import hashlib
import json
import unittest

from evidence import SCHEMA, render_summary, strict_object, reject_constant, validate


def digest(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def fixture():
    # Entirely invented corpus; hashes are declarations, not real publications.
    positive, negative = "Fixture method A improves score.", "Fixture method A does not improve score."
    return {
        "schema": SCHEMA,
        "sources": [
            {"id": "s1", "title": "Synthetic positive", "locator": "fixture:s1",
             "published": "2026-01-01", "retrieved": "2026-01-02",
             "revision_sha256": digest("s1 revision"), "access": "quotable"},
            {"id": "s2", "title": "Synthetic negative", "locator": "fixture:s2",
             "published": None, "retrieved": "2026-01-02",
             "revision_sha256": digest("s2 revision"), "access": "quotable"},
        ],
        "excerpts": [
            {"id": "e1", "source_id": "s1", "source_sha256": digest("s1 revision"),
             "locator": "section 1", "text": positive, "local_ref": None, "excerpt_sha256": digest(positive)},
            {"id": "e2", "source_id": "s2", "source_sha256": digest("s2 revision"),
             "locator": "section 2", "text": negative, "local_ref": None, "excerpt_sha256": digest(negative)},
        ],
        "observations": [
            {"id": "o1", "run_id": "synthetic-run", "receipt_sha256": digest("synthetic receipt"),
             "metric": "score", "value": 4.0, "unit": "points", "seed": 7},
        ],
        "claims": [
            {"id": "c1", "text": "Method A improves score.", "kind": "literature",
             "supports": ["excerpt:e1"], "contradicts": ["excerpt:e2"], "uncertainty": "Conflicting fixtures."},
            {"id": "c2", "text": "Method B might improve score.", "kind": "hypothesis",
             "supports": [], "contradicts": [], "uncertainty": "Not tested."},
            {"id": "c3", "text": "Method C is best.", "kind": "unsupported",
             "supports": [], "contradicts": [], "uncertainty": "No source."},
            {"id": "c4", "text": "Synthetic run reports 4 points.", "kind": "observation",
             "supports": ["observation:o1"], "contradicts": [], "uncertainty": "Receipt not checked."},
        ],
        "reports": [{"id": "r1", "claim_ids": ["c4", "c1", "c2", "c3"],
                     "limitations": "Synthetic corpus; no empirical results."}],
    }


class EvidenceTests(unittest.TestCase):
    def assert_error(self, bundle, fragment):
        verdict = validate(bundle)
        self.assertTrue(any(fragment in e for e in verdict["errors"]), verdict)
        with self.assertRaises(ValueError):
            render_summary(bundle)

    def test_valid_but_not_verified(self):
        b = fixture()
        v = validate(b)
        self.assertEqual(v["errors"], [])
        for expected in ("publication date unknown", "contradictory evidence", "hypothesis remains unverified",
                         "unsupported remains unverified", "external receipt not independently verified",
                         "source revision/authenticity not independently verified"):
            self.assertTrue(any(expected in x for x in v["unresolved"]), expected)
        self.assertEqual(render_summary(b)["status"], "review_required")

    def test_deterministic_export_and_no_mutation(self):
        b = fixture()
        before = copy.deepcopy(b)
        a = render_summary(b)
        self.assertEqual(b, before)
        for k in ("sources", "excerpts", "claims", "reports", "observations"):
            b[k].reverse()
        b["reports"][0]["claim_ids"].reverse()
        self.assertEqual(a, render_summary(b))
        self.assertNotIn("Fixture method A improves score.", json.dumps(a))

    def test_reference_and_hash_failures(self):
        cases = [
            ("excerpts", "source_id", "missing", "unknown source"),
            ("excerpts", "source_sha256", "0" * 64, "source revision mismatch"),
            ("excerpts", "excerpt_sha256", "0" * 64, "inline excerpt digest mismatch"),
            ("claims", "supports", ["excerpt:missing"], "dangling reference"),
            ("claims", "supports", ["excerpt:e1", "excerpt:e1"], "duplicate reference"),
            ("claims", "contradicts", ["excerpt:e1"], "same reference supports and contradicts"),
            ("reports", "claim_ids", ["missing"], "unknown claim id"),
            ("reports", "claim_ids", ["c1", "c1"], "duplicate claim id"),
            ("observations", "receipt_sha256", "bad", "invalid receipt digest"),
        ]
        for section, field, value, expected in cases:
            with self.subTest(section=section, field=field, value=value):
                b = fixture()
                b[section][0][field] = value
                self.assert_error(b, expected)

    def test_unknown_access_fails_closed(self):
        for access in ("restricted", "unknown"):
            b = fixture()
            b["sources"][0]["access"] = access
            self.assert_error(b, "inline excerpt not authorized")
            b["excerpts"][0]["text"] = None
            b["excerpts"][0]["local_ref"] = "opaque-id-not-opened"
            verdict = validate(b)
            self.assertEqual(verdict["errors"], [])
            self.assertIn("excerpts/e1: local excerpt content not verified", verdict["unresolved"])

    def test_claim_classification(self):
        for kind, support, expected in (
            ("literature", [], "requires excerpt support"),
            ("observation", ["excerpt:e1"], "requires observation support"),
            ("interpretation", [], "interpretation requires support"),
            ("unsupported", ["excerpt:e1"], "cannot declare support"),
            ("invalid", [], "invalid claim kind"),
        ):
            b = fixture()
            b["claims"][0].update(kind=kind, supports=support)
            self.assert_error(b, expected)

    def test_schema_and_types(self):
        b = fixture()
        b["claims"].append(copy.deepcopy(b["claims"][0]))
        self.assert_error(b, "duplicate id")
        b = fixture()
        b["sources"][0]["published"] = "2026-02-30"
        self.assert_error(b, "invalid published date")
        for value in (True, float("nan"), float("inf"), "4", None):
            b = fixture()
            b["observations"][0]["value"] = value
            self.assert_error(b, "value must be a finite number")
        b = fixture()
        b["claims"][0]["status"] = "accepted"
        self.assert_error(b, "invalid fields")
        b = fixture()
        b["excerpts"][0]["local_ref"] = "also-provided"
        self.assert_error(b, "exactly one")
        b = fixture()
        b["claims"][0]["supports"] = [[], 1, None, {}]
        self.assert_error(b, "invalid evidence reference")
        b = fixture()
        b["excerpts"][0]["source_id"] = []
        self.assert_error(b, "unknown source")
        b = fixture()
        b["reports"][0]["claim_ids"] = [[]]
        self.assert_error(b, "unknown claim id")

    def test_strict_json(self):
        with self.assertRaises(ValueError):
            json.loads('{"id":"x","id":"y"}', object_pairs_hook=strict_object)
        with self.assertRaises(ValueError):
            json.loads('{"value":NaN}', parse_constant=reject_constant)

    def test_no_claims_cannot_create_accepted_report(self):
        b = fixture()
        b["reports"][0]["claim_ids"] = []
        self.assert_error(b, "claim_ids must be a nonempty list")


if __name__ == "__main__":
    unittest.main()
