"""Synthetic E01 records only; no experiment runner or inference."""
import copy
import hashlib
import json
import unittest
from bridge import BindingError, bind_baseline_metric, hashing, ledger

B, E = "b"*64, "e"*64


def fixture():
    spec = {"id": "study", "baseline": {"hash": B}, "evaluator": {"hash": E}}
    rep = {"evaluation": 1, "seed": 7, "status": "ok", "returncode": 0,
           "timed_out": False, "gates_passed": True, "candidate_hash_before": B,
           "candidate_hash_after": B, "evaluator_hash_before": E,
           "evaluator_hash_after": E, "metrics": {"cost": 42}}
    return [
        {"kind": "header", "schema": "hermeslab.experiment/1", "engine_version": "1.1.0",
         "experiment": "study", "spec": spec, "spec_hash": hashing.json_hash(spec),
         "baseline_pin": B, "evaluator_pin": E},
        {"kind": "evaluation-start", "evaluation": 1, "seed": 7,
         "label": "baseline", "tree_hash": B},
        {"kind": "baseline", "candidate": "baseline", "status": "ok",
         "tree_hash": B, "repeats": [rep]},
        {"kind": "stop", "reason": "proposer-exhausted"},
        {"kind": "final", "decision": "no-improvement", "evaluations": 1,
         "evaluator_unchanged": True, "evaluator_hash_final": E},
    ]


def seal(records):
    rows = copy.deepcopy(records)
    prev = ledger.GENESIS
    for i, row in enumerate(rows):
        row.update(seq=i, prev=prev)
        row["hash"] = prev = ledger.record_hash(row)
    raw = "".join(json.dumps(row, sort_keys=True)+"\n" for row in rows).encode()
    anchor = {"ledger_sha256": hashlib.sha256(raw).hexdigest(), "final_hash": prev,
              "record_count": len(rows), "experiment_id": "study", "run_id": "run-one",
              "spec_hash": rows[0]["spec_hash"], "evaluator_pin": E}
    return raw, anchor


def bind(raw, anchor, **kwargs):
    options = dict(evaluation=1, metric="cost", unit="calls", observation_id="o1")
    options.update(kwargs)
    return bind_baseline_metric(raw, anchor=anchor, **options)


class BridgeTests(unittest.TestCase):
    def test_metric_and_nonacceptance(self):
        raw, anchor = seal(fixture())
        out = bind(raw, anchor)
        self.assertEqual(out["observation"], {"id": "o1", "run_id": "run-one",
            "receipt_sha256": out["binding"]["result_record_hash"],
            "metric": "cost", "value": 42, "unit": "calls", "seed": 7})
        self.assertEqual(out["binding"]["status"], "ledger_bound_review_required")
        self.assertIn("external anchor custody", out["unresolved"])

    def test_suffix_deletion_and_rehash_against_external_anchor(self):
        raw, anchor = seal(fixture())
        with self.assertRaises(BindingError):
            bind(raw.rsplit(b"\n", 2)[0]+b"\n", anchor)
        changed = fixture()
        changed[2]["repeats"][0]["metrics"]["cost"] = 99
        rewritten, _ = seal(changed)
        with self.assertRaises(BindingError):
            bind(rewritten, anchor)

    def test_wrong_anchor_and_unterminated_snapshot(self):
        raw, anchor = seal(fixture())
        for patch in ({"final_hash": "0"*64}, {"record_count": 4},
                      {"evaluator_pin": "0"*64}, {"experiment_id": "other"}):
            with self.subTest(patch=patch), self.assertRaises(BindingError):
                bind(raw, {**anchor, **patch})
        cut = raw[:-1]
        with self.assertRaises(BindingError):
            bind(cut, {**anchor, "ledger_sha256": hashlib.sha256(cut).hexdigest()})

    def test_reservation_and_gate_controls_even_with_matching_byte_pin(self):
        for section, patch in (
            ("start", {"label": "c0001"}), ("start", {"seed": 8}),
            ("start", {"evaluation": True}), ("start", {"tree_hash": "0"*64}),
            ("repeat", {"gates_passed": False}), ("repeat", {"status": "crash"}),
            ("repeat", {"returncode": True}), ("repeat", {"timed_out": True}),
            ("repeat", {"candidate_hash_after": "0"*64}),
            ("repeat", {"evaluator_hash_before": "0"*64}),
            ("final", {"evaluator_unchanged": False}), ("final", {"evaluations": 2}),
        ):
            rows = fixture()
            target = {"start": rows[1], "repeat": rows[2]["repeats"][0], "final": rows[-1]}[section]
            target.update(patch)
            with self.subTest(section=section, patch=patch), self.assertRaises(BindingError):
                bind(*seal(rows))

    def test_duplicate_result_and_missing_metric(self):
        rows = fixture()
        rows[2]["repeats"] *= 2
        with self.assertRaises(BindingError):
            bind(*seal(rows))
        with self.assertRaises(BindingError):
            bind(*seal(fixture()), metric="unknown")

    def test_bool_metric_and_non_numeric_rejected(self):
        for value in (True, "42", None):
            rows = fixture()
            rows[2]["repeats"][0]["metrics"]["cost"] = value
            with self.subTest(value=value), self.assertRaises(BindingError):
                bind(*seal(rows))

    def test_missing_final_and_duplicate_header(self):
        for rows in (fixture()[:-1], [fixture()[0], *fixture()]):
            with self.assertRaises(BindingError):
                bind(*seal(rows))

    def test_duplicate_json_keys_and_chain_corruption(self):
        raw, anchor = seal(fixture())
        for edited in (raw.replace(b'"kind": "header"', b'"kind": "header", "kind": "header"', 1),
                       raw.replace(b'"cost": 42', b'"cost": 43', 1)):
            with self.assertRaises(BindingError):
                bind(edited, {**anchor, "ledger_sha256": hashlib.sha256(edited).hexdigest()})


if __name__ == "__main__":
    unittest.main()
