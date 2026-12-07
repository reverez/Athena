import json
import unittest

from bridge import bind_observation, canonical, digest


def synthetic():
    # Synthetic small-case receipt; no study execution.
    metrics = {"cards": 2, "riffles": 1, "numerator": "1",
               "denominator": "4", "exact_match": True}
    record = {"seed": 42, "evaluation": 3, "status": "ok", "returncode": 0,
              "timed_out": False, "evaluator_hash_before": "a" * 64,
              "evaluator_hash_after": "a" * 64, "metrics": metrics}
    result = canonical({"metrics": metrics})
    registration = {"run_id": "test-run", "observation_id": "obs-1",
                    "evaluation": 3, "engine_seed": 42, "cards": 2, "riffles": 1,
                    "evaluator_sha256": "a" * 64,
                    "evaluation_sha256": digest(canonical(record)),
                    "result_sha256": digest(result),
                    "candidate_tree_sha256": "b" * 64,
                    "ledger_head_sha256": "c" * 64}
    return record, result, registration


def bind(record, result, reg):
    return bind_observation(evaluation_record_bytes=canonical(record),
                            result_file_bytes=result, registration=reg)


class ReceiptBridgeTests(unittest.TestCase):
    def test_exact_descriptor_and_seed_semantics(self):
        rec, raw, reg = synthetic()
        obs = bind(rec, raw, reg)
        self.assertEqual(obs["value"], {"numerator": "1", "denominator": "4"})
        self.assertIsNone(obs["sampling"]["scientific_seed"])
        self.assertEqual(obs["sampling"]["e01_administrative_seed"], 42)
        self.assertEqual(obs["status"], "review_required")
        self.assertEqual(obs["evidence"]["ledger_head_sha256"], "c" * 64)

    def test_pin_mismatch(self):
        rec, raw, reg = synthetic()
        with self.assertRaises(ValueError):
            bind(rec, raw + b" ", reg)
        rec["evaluation"] = 4
        with self.assertRaises(ValueError):
            bind(rec, raw, reg)

    def test_result_metrics_mismatch_even_with_new_result_pin(self):
        rec, raw, reg = synthetic()
        raw = canonical({"metrics": rec["metrics"] | {"numerator": "2"}})
        reg["result_sha256"] = digest(raw)
        with self.assertRaises(ValueError):
            bind(rec, raw, reg)

    def test_bad_execution_status_even_with_record_pin(self):
        for updates in ({"status": "crash"}, {"returncode": True},
                        {"timed_out": True}, {"cancelled": True},
                        {"evaluator_hash_after": "d" * 64}, {"seed": False},
                        {"evaluation": 9}):
            rec, raw, reg = synthetic()
            rec.update(updates)
            reg["evaluation_sha256"] = digest(canonical(rec))
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                bind(rec, raw, reg)

    def test_wrong_registered_inputs(self):
        rec, raw, reg = synthetic()
        reg["cards"] = 3
        with self.assertRaises(ValueError):
            bind(rec, raw, reg)

    def test_invalid_exact_metric_even_when_consistent(self):
        for updates in ({"numerator": "2", "denominator": "8"},
                        {"denominator": "0"}, {"numerator": "01"},
                        {"numerator": "5"}, {"exact_match": False},
                        {"exact_match": 1}, {"cards": True}, {"extra": 1}):
            rec, raw, reg = synthetic()
            rec["metrics"].update(updates)
            raw = canonical({"metrics": rec["metrics"]})
            reg["evaluation_sha256"] = digest(canonical(rec))
            reg["result_sha256"] = digest(raw)
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                bind(rec, raw, reg)

    def test_bad_registration(self):
        for key, value in (("engine_seed", None), ("evaluation", True),
                           ("ledger_head_sha256", ""), ("run_id", "../run")):
            rec, raw, reg = synthetic()
            reg[key] = value
            with self.assertRaises(ValueError):
                bind(rec, raw, reg)

    def test_bad_json_and_size(self):
        rec, raw, reg = synthetic()
        for bad in (b'{"metrics":{},"metrics":{}}', b'{"metrics":1e999}',
                    b" " * 65537, b"\xff", b"[]"):
            reg["result_sha256"] = digest(bad)
            with self.assertRaises(ValueError):
                bind(rec, bad, reg)


if __name__ == "__main__":
    unittest.main()
