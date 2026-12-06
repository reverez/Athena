import copy
import json
import unittest

from evidence import prepare_next_turn, verify_occupancy
from fixture import digest, generate, score


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = generate(314, 400, "compose")

    def records(self):
        f = dict(
            task_id=self.fixture.manifest["task_id"],
            prompt_sha256=digest(self.fixture.prompt),
            serialized_sha256=digest("synthetic serialization"),
            tokenizer_sha256=digest("synthetic tokenizer"),
            template_sha256=digest("synthetic template"),
            route_config_sha256=digest("synthetic config"),
            evaluator_sha256=digest("synthetic evaluator"),
            count_semantics="full_serialized_input/v1",
            target=16384, planned_tokens=16384, context_limit=17000,
            output_reserve=512, tolerance_ppm=10000,
            marker_offsets={"early": 1638, "middle": 8192, "late": 14745},
        )
        r = copy.deepcopy(f)
        r.update(backend_input_tokens=16384, source="backend_reported",
                 truncated=False, admitted=True)
        return f, r

    def test_valid_declared_control(self):
        f, r = self.records()
        self.assertTrue(verify_occupancy(self.fixture, f, r)["declared_evidence_pass"])

    def test_each_pin_and_task_mismatch(self):
        f, r = self.records()
        for key in [k for k in f if k.endswith("_sha256")] + ["task_id"]:
            with self.subTest(key=key):
                self.assertFalse(verify_occupancy(self.fixture, f,
                    dict(r, **{key: "different"}))["declared_evidence_pass"])
        f["prompt_sha256"] = r["prompt_sha256"] = digest("other prompt")
        self.assertFalse(verify_occupancy(self.fixture, f, r)["declared_evidence_pass"])

    def test_receipt_refusals(self):
        f, r = self.records()
        for change in (
            {"backend_input_tokens": None}, {"backend_input_tokens": True},
            {"backend_input_tokens": 16383}, {"source": "planned"},
            {"truncated": None}, {"truncated": True}, {"admitted": False},
            {"count_semantics": "unknown"}, {"context_limit": 18000},
            {"output_reserve": 1},
        ):
            with self.subTest(change=change):
                self.assertFalse(verify_occupancy(self.fixture, f, r | change)["declared_evidence_pass"])

    def test_both_declarations_inconsistent_with_constraints(self):
        for changes in ({"context_limit": 16384}, {"tolerance_ppm": True},
                        {"target": 15000}, {"count_semantics": "unknown"}):
            f, r = self.records()
            self.assertFalse(verify_occupancy(self.fixture, f | changes, r | changes)["declared_evidence_pass"])
        self.assertFalse(verify_occupancy(self.fixture, None, {})["declared_evidence_pass"])

    def test_explicit_tolerance_required(self):
        f, r = self.records()
        del f["tolerance_ppm"]
        self.assertIn("invalid_tolerance", verify_occupancy(self.fixture, f, r)["reasons"])

    def test_markerless_next_turn_cannot_pass_occupancy(self):
        second = prepare_next_turn(self.fixture, json.dumps(self.fixture.private_expected))
        f, r = self.records()
        for record in (f, r):
            record.update(task_id=second.manifest["task_id"], prompt_sha256=digest(second.prompt))
        result = verify_occupancy(second, f, r)
        self.assertFalse(result["declared_evidence_pass"])
        self.assertIn("missing_or_invalid_fixture_anchors", result["reasons"])

    def test_marker_positions_and_types(self):
        for offsets in ({"early": 1, "middle": 8192, "late": 14745},
                        {"early": True, "middle": 8192, "late": 14745},
                        {"early": 1638, "middle": 8192}):
            f, r = self.records()
            self.assertFalse(verify_occupancy(self.fixture,
                dict(f, marker_offsets=offsets), dict(r, marker_offsets=offsets))["declared_evidence_pass"])
        f, r = self.records()
        r["marker_offsets"]["early"] = float(f["marker_offsets"]["early"])
        self.assertFalse(verify_occupancy(self.fixture, f, r)["declared_evidence_pass"])

    def test_next_turn_binding_and_no_answer_in_prompt(self):
        raw = json.dumps(self.fixture.private_expected)
        second = prepare_next_turn(self.fixture, raw)
        self.assertEqual(second.manifest["prior_response_sha256"], digest(raw))
        self.assertEqual(second.manifest["prior_prompt_sha256"], digest(self.fixture.prompt))
        self.assertEqual(second.manifest["history_status"], "unverified")
        self.assertNotIn(second.private_expected["last_key"], second.prompt)
        self.assertTrue(score(second, json.dumps(second.private_expected))["passed"])
        self.assertFalse(score(second, json.dumps(dict(second.private_expected, total=0)))["passed"])

    def test_next_turn_requires_correct_compose(self):
        for raw in ("{}", "not json", json.dumps(dict(self.fixture.private_expected, sum=0))):
            with self.assertRaises(ValueError):
                prepare_next_turn(self.fixture, raw)
        other = generate(314, 400, "early")
        with self.assertRaises(ValueError):
            prepare_next_turn(other, json.dumps(other.private_expected))


if __name__ == "__main__":
    unittest.main()
