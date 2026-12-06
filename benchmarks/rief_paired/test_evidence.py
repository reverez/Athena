import copy
import hashlib
import json
import unittest

from evidence import check, review_report
from test_paired import fixture


COMMON = ("pair_id", "arm", "run_id", "protocol_sha256", "workspace_sha256",
          "spec_sha256", "evaluator_sha256", "profile_sha256")


def store(blobs, data):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    key = hashlib.sha256(raw).hexdigest()
    blobs[key] = raw
    return key


def examples():
    manifest, rows = fixture()
    blobs = {}
    now = 1800000000000
    for row in rows:
        execution = {k: row[k] for k in COMMON + (
            "elapsed_ms", "attempts", "interventions", "outcome", "candidate_sha256")}
        execution.update(schema="athena.rief-execution-envelope/1",
                         started_utc_ms=now, ended_utc_ms=now + row["elapsed_ms"])
        now += row["elapsed_ms"] + 100
        row["execution_receipt_sha256"] = store(blobs, execution)
        evaluation = {k: row[k] for k in COMMON + (
            "candidate_sha256", "verdict", "execution_receipt_sha256")}
        evaluation.update(schema="athena.rief-evaluation-envelope/1", reviewer_id="reviewer")
        row["evaluator_receipt_sha256"] = store(blobs, evaluation)
    return manifest, rows, blobs


def replace_eval(row, blobs, **changes):
    evaluation = json.loads(blobs[row["evaluator_receipt_sha256"]])
    evaluation.update(changes)
    row["evaluator_receipt_sha256"] = store(blobs, evaluation)


def replace_exec(row, blobs, **changes):
    execution = json.loads(blobs[row["execution_receipt_sha256"]])
    execution.update(changes)
    row["execution_receipt_sha256"] = store(blobs, execution)
    if row["verdict"] != "not_run":
        replace_eval(row, blobs, execution_receipt_sha256=row["execution_receipt_sha256"])


class EvidenceTests(unittest.TestCase):
    def test_complete_declared_control(self):
        m, rows, blobs = examples()
        before = copy.deepcopy((m, rows, blobs))
        report = review_report(m, rows, blobs)
        self.assertEqual(report["status"], "bound_declarations_review_required")
        self.assertEqual(report["accounting"]["overall"]["arms"]["athena"]["accepted_per_hour"], 90)
        self.assertEqual(before, (m, rows, blobs))
        self.assertTrue(check(m, list(reversed(rows)), blobs)["bound"])

    def test_missing_or_tampered_bytes_block(self):
        for action in ("remove", "tamper"):
            m, rows, blobs = examples()
            key = rows[0]["execution_receipt_sha256"]
            if action == "remove":
                del blobs[key]
            else:
                blobs[key] += b" "
            report = review_report(m, rows, blobs)
            self.assertIsNone(report["accounting"])
            self.assertEqual(report["status"], "evidence_blocked_no_comparison")

    def test_valid_hash_wrong_binding(self):
        m, rows, blobs = examples()
        replace_eval(rows[0], blobs, candidate_sha256="a" * 64)
        self.assertFalse(check(m, rows, blobs)["bound"])
        m, rows, blobs = examples()
        replace_exec(rows[0], blobs, attempts=True)
        self.assertFalse(check(m, rows, blobs)["bound"])

    def test_clock_order_and_overlap(self):
        for start in (1799999990000, 1800000000001):
            m, rows, blobs = examples()
            replace_exec(rows[1], blobs, started_utc_ms=start,
                         ended_utc_ms=start + rows[1]["elapsed_ms"])
            self.assertTrue(any("order/overlap" in e for e in check(m, rows, blobs)["errors"]))
        m, rows, blobs = examples()
        replace_exec(rows[0], blobs, ended_utc_ms=1800000000001)
        self.assertTrue(any("UTC/elapsed" in e for e in check(m, rows, blobs)["errors"]))

    def test_evaluator_is_bound_to_execution(self):
        m, rows, blobs = examples()
        replace_eval(rows[0], blobs, execution_receipt_sha256="b" * 64)
        self.assertFalse(check(m, rows, blobs)["bound"])
        m, rows, blobs = examples()
        replace_eval(rows[0], blobs, reviewer_id="")
        self.assertFalse(check(m, rows, blobs)["bound"])

    def test_incomplete_and_quota(self):
        m, rows, blobs = examples()
        self.assertIsNone(review_report(m, rows[:-1], blobs)["accounting"])
        rows[3]["outcome"] = "quota"
        replace_exec(rows[3], blobs, outcome="quota")
        report = review_report(m, rows, blobs)
        self.assertEqual(report["accounting"]["status"], "incomplete_no_comparison")
        self.assertIsNone(report["accounting"]["overall"]["arms"]["athena"]["accepted_per_hour"])

    def test_no_evaluation_is_not_acceptance(self):
        m, rows, blobs = examples()
        rows[0].update(verdict="not_run", evaluator_receipt_sha256=None)
        report = review_report(m, rows, blobs)
        self.assertEqual(report["accounting"]["overall"]["arms"]["athena"]["accepted"], 0)

    def test_duplicate_json_refused_even_with_matching_digest(self):
        m, rows, blobs = examples()
        raw = b'{"schema":"x","schema":"y"}'
        key = hashlib.sha256(raw).hexdigest()
        blobs[key] = raw
        rows[0]["execution_receipt_sha256"] = key
        self.assertFalse(check(m, rows, blobs)["bound"])


if __name__ == "__main__":
    unittest.main()
