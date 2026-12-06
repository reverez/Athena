import json
import unittest

from fixture import CASES, assess_occupancy, digest, generate, score


class ContextFoundationTests(unittest.TestCase):
    def test_determinism_and_seed_separation(self):
        a = generate(123, 300, "compose")
        self.assertEqual(a, generate(123, 300, "compose"))
        self.assertNotEqual(a.prompt, generate(124, 300, "compose").prompt)
        self.assertEqual(a.manifest["prompt_sha256"], digest(a.prompt))
        self.assertIsNone(a.manifest["token_count"])
        self.assertNotIn("seed", a.manifest)

    def test_record_bands_and_offsets(self):
        f = generate(11, 300)
        for name, target in (("early", .1), ("middle", .5), ("late", .9)):
            pos = f.manifest["positions"][name]
            self.assertAlmostEqual(pos["record_index"] / 300, target)
            self.assertIn("version=2", f.prompt[pos["char_start"]:pos["char_end"]])
        self.assertEqual(f.manifest["token_position_status"], "unmeasured")

    def test_all_reference_answers(self):
        for case in CASES:
            with self.subTest(case=case):
                f = generate(12, 300, case)
                self.assertTrue(score(f, json.dumps(f.private_expected))["passed"])

    def test_wrong_values_and_types(self):
        f = generate(12, 300, "early")
        for value in (True, 1.0, str(f.private_expected["value"]), -1):
            ans = dict(f.private_expected, value=value)
            self.assertFalse(score(f, json.dumps(ans))["passed"])

    def test_strict_json_and_fields(self):
        f = generate(12, 300, "early")
        for raw in ('{"key":"x","key":"y"}', "not JSON", "[]", "{}",
                    json.dumps(dict(f.private_expected, extra=1)),
                    "text " + json.dumps(f.private_expected)):
            self.assertFalse(score(f, raw)["passed"])
        self.assertFalse(score(f, " " * 16385)["passed"])

    def test_composition_reports_partial_failure(self):
        f = generate(12, 300, "compose")
        ans = dict(f.private_expected, sum=f.private_expected["sum"] + 1)
        v = score(f, json.dumps(ans))
        self.assertFalse(v["passed"])
        self.assertTrue(v["fields"]["values"])
        self.assertFalse(v["fields"]["sum"])

    def test_distractor_and_missing(self):
        f = generate(12, 300, "distractor")
        self.assertFalse(score(f, json.dumps(dict(f.private_expected, version=1,
                            value=f.private_expected["value"] + 1)))["passed"])
        f = generate(12, 300, "missing")
        self.assertFalse(score(f, json.dumps(dict(f.private_expected, value=0)))["passed"])
        self.assertNotIn(f.private_expected["key"] + " |", f.prompt)

    def test_continuation_wrong_prior(self):
        f = generate(12, 300, "continuation")
        self.assertFalse(score(f, json.dumps(dict(f.private_expected,
                            prior_balance=f.private_expected["prior_balance"] + 1)))["passed"])

    def test_fixture_bounds(self):
        for seed, n, case in ((-1, 300, "early"), (True, 300, "early"),
                              (1, 29, "early"), (1, 20001, "early"),
                              (1, 300, "unknown")):
            with self.assertRaises(ValueError):
                generate(seed, n, case)

    def test_occupancy_fail_closed(self):
        base = dict(target=16384, measured_input=16384, context_limit=18000,
                    reserve=512, truncated=False)
        cases = [
            ({}, "within_tolerance"),
            ({"measured_input": None}, "unverified"),
            ({"truncated": None}, "unverified"),
            ({"truncated": True}, "truncated"),
            ({"measured_input": 15000}, "outside_tolerance"),
            ({"context_limit": 16384}, "not_admissible"),
            ({"measured_input": 17900}, "not_admissible"),
        ]
        for updates, expected in cases:
            self.assertEqual(assess_occupancy(**(base | updates)), expected)
        with self.assertRaises(ValueError):
            assess_occupancy(**(base | {"measured_input": True}))


if __name__ == "__main__":
    unittest.main()
