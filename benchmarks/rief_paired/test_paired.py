"""Synthetic independent controls for paired RIEF accounting."""
import copy
import hashlib
import json
import unittest

from paired import digest, summarize, validate_manifest, validate_receipts, strict_object, reject_constant


def pin(s):
    return hashlib.sha256(s.encode()).hexdigest()


def fixture():
    profiles = {"athena": pin("local-profile"), "opus": pin("comparator-profile")}
    pairs = [
        {"id": "p1", "stratum": "repair", "task_id": "synthetic-repair", "seed": 1,
         "workspace_sha256": pin("workspace1"), "spec_sha256": pin("spec1"),
         "evaluator_sha256": pin("eval1"), "budget_ms": 100000, "attempt_cap": 2,
         "arm_order": ["athena", "opus"]},
        {"id": "p2", "stratum": "build", "task_id": "synthetic-build", "seed": 2,
         "workspace_sha256": pin("workspace2"), "spec_sha256": pin("spec2"),
         "evaluator_sha256": pin("eval2"), "budget_ms": 100000, "attempt_cap": 2,
         "arm_order": ["opus", "athena"]},
    ]
    manifest = {"schema": "athena.rief-paired/1", "study_id": "synthetic", "profiles": profiles, "pairs": pairs}
    # p1 Athena accepted in 10 s; p1 Opus accepted in 20 s;
    # p2 Athena fails in 30 s; p2 Opus accepts in 40 s.
    rows = []
    for i, (p, arm, ms, verdict) in enumerate([
        (pairs[0], "athena", 10000, "pass"), (pairs[0], "opus", 20000, "pass"),
        (pairs[1], "opus", 40000, "pass"), (pairs[1], "athena", 30000, "fail"),
    ]):
        rows.append({
            "pair_id": p["id"], "arm": arm, "run_id": f"run-{i}", "protocol_sha256": digest(manifest),
            **{k: p[k] for k in ("workspace_sha256", "spec_sha256", "evaluator_sha256")},
            "profile_sha256": profiles[arm], "elapsed_ms": ms, "attempts": 1, "interventions": i,
            "outcome": "completed" if verdict == "pass" else "failed", "verdict": verdict,
            "candidate_sha256": pin(f"candidate-{i}"), "evaluator_receipt_sha256": pin(f"evaluation-{i}"),
            "execution_receipt_sha256": pin(f"execution-{i}"),
        })
    return manifest, rows


class PairedTests(unittest.TestCase):
    def test_denominator_includes_failures(self):
        m, r = fixture()
        report = summarize(m, r)
        self.assertEqual(report["status"], "complete_receipts_review_required")
        a, o = (report["overall"]["arms"][arm] for arm in ("athena", "opus"))
        self.assertEqual((a["accepted"], a["wall_ms"], a["accepted_per_hour"]), (1, 40000, 90))
        self.assertEqual((o["accepted"], o["wall_ms"], o["accepted_per_hour"]), (2, 60000, 120))
        self.assertEqual(report["overall"]["paired_acceptance"], {"athena_only": 0, "opus_only": 1, "same": 1})
        self.assertEqual(report["overall"]["median_paired_wall_delta_ms_athena_minus_opus"], -10000)
        self.assertEqual(report["strata"]["build"]["arms"]["athena"]["accepted"], 0)

    def test_censored_and_missing_disable_all_rates(self):
        m, r = fixture()
        for rows in (r[:-1], r[:3] + [dict(r[3], outcome="quota")]):
            report = summarize(m, rows)
            self.assertEqual(report["status"], "incomplete_no_comparison")
            for group in (report["overall"], *report["strata"].values()):
                self.assertIsNone(group["paired_acceptance"])
                self.assertIsNone(group["median_paired_wall_delta_ms_athena_minus_opus"])
                self.assertTrue(all(a["accepted_per_hour"] is None for a in group["arms"].values()))
        self.assertEqual(summarize(m, [])["overall"]["arms"]["athena"]["wall_ms"], 0)

    def test_candidate_pass_is_not_completed_task(self):
        m, r = fixture()
        for changes in ({"outcome": "timeout"}, {"outcome": "aborted"}, {"elapsed_ms": 100001}, {"attempts": 3}):
            rows = copy.deepcopy(r)
            rows[0].update(changes)
            a = summarize(m, rows)["overall"]["arms"]["athena"]
            self.assertEqual(a["candidate_pass"], 1)
            self.assertEqual(a["accepted"], 0)
            self.assertEqual(a["accepted_per_hour"], 0)
            self.assertEqual(a["budget_breaches"], int("elapsed_ms" in changes or "attempts" in changes))

    def test_frozen_manifest_and_pins(self):
        m, r = fixture()
        for key in ("protocol_sha256", "workspace_sha256", "spec_sha256", "evaluator_sha256", "profile_sha256"):
            rows = copy.deepcopy(r)
            rows[0][key] = pin("wrong")
            self.assertTrue(any("pin mismatch " + key in x for x in validate_receipts(m, rows)))
        m["pairs"][0]["budget_ms"] += 1
        self.assertTrue(any("pin mismatch protocol_sha256" in x for x in validate_receipts(m, r)))

    def test_duplicates_and_unplanned_runs(self):
        m, r = fixture()
        self.assertTrue(any("duplicate pair/arm" in x for x in validate_receipts(m, r + [r[0]])))
        rows = copy.deepcopy(r)
        rows[1]["run_id"] = rows[0]["run_id"]
        self.assertTrue(any("duplicate run_id" in x for x in validate_receipts(m, rows)))
        rows[1]["pair_id"] = "not-planned"
        self.assertTrue(any("unknown pair or arm" in x for x in validate_receipts(m, rows)))

    def test_invalid_types_and_unverified_results(self):
        m, r = fixture()
        for changes in ({"elapsed_ms": 0}, {"elapsed_ms": True}, {"attempts": -1}, {"interventions": 0.5},
                        {"attempts": 0}, {"candidate_sha256": None}, {"evaluator_receipt_sha256": None},
                        {"execution_receipt_sha256": ""}, {"outcome": []}, {"verdict": "unknown"}):
            rows = copy.deepcopy(r)
            rows[0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                summarize(m, rows)
        rows = copy.deepcopy(r)
        rows[0].update(verdict="not_run", evaluator_receipt_sha256=None, candidate_sha256=None)
        self.assertEqual(summarize(m, rows)["overall"]["arms"]["athena"]["accepted"], 0)

    def test_manifest_validation(self):
        m, _ = fixture()
        for changes in ({"arm_order": ["athena", "athena"]}, {"budget_ms": False},
                        {"attempt_cap": 0}, {"seed": -1}, {"id": []}, {"workspace_sha256": "bad"}):
            altered = copy.deepcopy(m)
            altered["pairs"][0].update(changes)
            self.assertTrue(validate_manifest(altered), changes)
        m["pairs"].append(copy.deepcopy(m["pairs"][0]))
        self.assertTrue(any("duplicate pair id" in x for x in validate_manifest(m)))

    def test_no_mutation_and_order_independence(self):
        m, r = fixture()
        original = copy.deepcopy((m, r))
        report = summarize(m, r)
        self.assertEqual((m, r), original)
        self.assertEqual(summarize(m, list(reversed(r))), report)

    def test_json_strictness(self):
        with self.assertRaises(ValueError):
            json.loads('{"a":1,"a":2}', object_pairs_hook=strict_object)
        with self.assertRaises(ValueError):
            json.loads('{"value":Infinity}', parse_constant=reject_constant)


if __name__ == "__main__":
    unittest.main()
