import hashlib
import json
import unittest

from hermeslab.experiments import hashing, ledger
from ledger_adapter import review_ledger
from test_paired import record

B = "b" * 64
E = "e" * 64
C = "c" * 64

def fixture():
    r, seeds = record([3, 8, -2])
    r.update(candidate="c1", seeds=seeds)
    spec = {"seeds": {"reproduction": seeds}, "baseline": {"hash": B},
            "evaluator": {"hash": E}}
    h = hashing.json_hash(spec)
    rows = [{"kind": "header", "spec": spec, "spec_hash": h,
             "baseline_pin": B, "evaluator_pin": E},
            {"kind": "candidate", "candidate": "c1", "status": "keep", "tree_hash": C},
            ]
    for collection, label, tree in (("baseline_repeats", "repro-baseline", B),
                                     ("repeats", "repro-c1", C)):
        for rep in r[collection]:
            ordinal = len(rows) - 1
            rows.append({"kind": "evaluation-start", "evaluation": ordinal, "label": label,
                         "tree_hash": tree, "seed": rep["seed"]})
            rep.update(evaluation=ordinal, returncode=0, timed_out=False,
                       candidate_hash_before=tree, candidate_hash_after=tree,
                       evaluator_hash_before=E, evaluator_hash_after=E)
    rows.extend([r, {"kind": "final", "best": "c1", "decision": "promote",
                     "evaluations": 6, "evaluator_unchanged": True, "evaluator_hash_final": E}])
    return rows, h

def encode(rows):
    prev = ledger.GENESIS
    for i, r in enumerate(rows):
        r.update(seq=i, prev=prev)
        r["hash"] = ledger.record_hash({k: v for k, v in r.items() if k != "hash"})
        prev = r["hash"]
    raw = ("\n".join(json.dumps(r) for r in rows) + "\n").encode()
    return raw, hashlib.sha256(raw).hexdigest()

class TestLedgerAdapter(unittest.TestCase):
    def test_valid_and_descriptive_only(self):
        rows, h = fixture()
        raw, pin = encode(rows)
        out = review_ledger(raw, pin, h, "sim_ms")
        self.assertEqual(out["candidate_tree_sha256"], C)
        self.assertEqual(out["analysis"]["median_difference"], 3)
        self.assertIsNone(out["analysis"]["interval"])

    def test_external_pin_mismatch(self):
        rows, h = fixture()
        raw, pin = encode(rows)
        with self.assertRaisesRegex(ValueError, "byte pin"):
            review_ledger(raw + b" ", pin, h, "sim_ms")
        with self.assertRaisesRegex(ValueError, "spec pin"):
            review_ledger(raw, pin, C, "sim_ms")

    def test_rehashed_semantic_mismatch(self):
        for idx, fields in ((-2, {"candidate": "c2"}), (-2, {"seeds": [999]}),
                            (-1, {"evaluator_hash_final": C}), (-1, {"decision": "not-reproduced"}),
                            (1, {"status": "discard"}), (0, {"baseline_pin": C})):
            rows, h = fixture()
            rows[idx].update(fields)
            raw, pin = encode(rows)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                review_ledger(raw, pin, h, "sim_ms")

    def test_incomplete_and_torn(self):
        rows, h = fixture()
        for selected in (rows[:-1], rows):
            raw, pin = encode(selected)
            if len(selected) == len(rows):
                raw = raw[:-1]
                pin = hashlib.sha256(raw).hexdigest()
            with self.assertRaises(ValueError):
                review_ledger(raw, pin, h, "sim_ms")

    def test_reproduction_failed_preserved(self):
        rows, h = fixture()
        rows[-2]["passed"] = False
        rows[-1]["decision"] = "not-reproduced"
        raw, pin = encode(rows)
        out = review_ledger(raw, pin, h, "sim_ms")
        self.assertEqual(out["analysis"]["status"], "incomplete_or_failed_reproduction")
        self.assertIsNone(out["analysis"]["median_difference"])

    def test_chain_edit_with_new_outer_pin(self):
        rows, h = fixture()
        raw, _ = encode(rows)
        raw = raw.replace(b'"sim_ms": 103', b'"sim_ms": 104', 1)
        with self.assertRaisesRegex(ValueError, "chain"):
            review_ledger(raw, hashlib.sha256(raw).hexdigest(), h, "sim_ms")

    def test_reservation_and_repeat_pin_mismatch(self):
        for fields in ({"evaluation": 1}, {"returncode": True}, {"timed_out": True},
                       {"candidate_hash_after": B}, {"evaluator_hash_before": C}):
            rows, h = fixture()
            rows[-2]["repeats"][0].update(fields)
            raw, pin = encode(rows)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                review_ledger(raw, pin, h, "sim_ms")

    def test_wrong_reservation_label_and_final_count(self):
        for idx, fields in ((2, {"label": "baseline"}), (-1, {"evaluations": 5})):
            rows, h = fixture()
            rows[idx].update(fields)
            raw, pin = encode(rows)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                review_ledger(raw, pin, h, "sim_ms")

if __name__ == "__main__":
    unittest.main()
