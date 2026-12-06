import copy
import json
import unittest

from fixture import continuation, generate, sha
from scoring import occupancy, score


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = generate("public-synthetic-control", 400)

    def test_deterministic_and_distinct(self):
        self.assertEqual(self.fixture, generate("public-synthetic-control", 400))
        other = generate("different-public-control", 400)
        self.assertNotEqual(self.fixture.prompt_sha256, other.prompt_sha256)
        self.assertTrue(set(self.fixture.marker_ids.values()).isdisjoint(other.marker_ids.values()))
        self.assertEqual(self.fixture.prompt_sha256, sha(self.fixture.prompt))

    def test_record_integrity(self):
        lines = self.fixture.prompt.splitlines()
        for name, ident in self.fixture.marker_ids.items():
            hits = [line for line in lines if line.startswith("ID=" + ident + " ")]
            self.assertEqual(len(hits), 2 if name == "middle" else 1)
            highest = max(hits, key=lambda line: int(line.split()[1].split("=")[1]))
            self.assertEqual(int(highest.split()[2].split("=")[1]), self.fixture.expected[name]["qty"])
        self.assertFalse(any(line.startswith("ID=" + self.fixture.expected["missing"]["id"]) for line in lines))

    def test_invalid_generator_args(self):
        for seed, rows in [("", 40), ("a", True), ("a", 39), ("a", 20001), (None, 40)]:
            with self.subTest(seed=seed, rows=rows), self.assertRaises(ValueError):
                generate(seed, rows)

    def test_score_separates_retrieval_and_composition(self):
        expected = self.fixture.expected
        self.assertTrue(score(json.dumps(expected), expected)["all_pass"])
        wrong = copy.deepcopy(expected)
        wrong["composition"]["total"] += 1
        verdict = score(json.dumps(wrong), expected)
        self.assertTrue(verdict["cases"]["early"])
        self.assertFalse(verdict["cases"]["composition"])
        self.assertFalse(verdict["all_pass"])

    def test_wrong_id_revision_missing_and_bool(self):
        expected = self.fixture.expected
        for key, field, value in [
            ("early", "id", "invented"),
            ("middle", "qty", expected["middle"]["qty"] + 1),
            ("late", "qty", True),
            ("missing", "status", "found"),
            ("composition", "ids", list(reversed(expected["composition"]["ids"]))),
        ]:
            with self.subTest(key=key):
                wrong = copy.deepcopy(expected)
                wrong[key][field] = value
                self.assertFalse(score(json.dumps(wrong), expected)["cases"][key])

    def test_reject_malformed_and_duplicate_json(self):
        expected = self.fixture.expected
        correct = json.dumps(expected)
        for bad in ["{}", "[]", correct + " prose", '{"early": 1, "early": 2}', '{"x":NaN}', "[" * 2000]:
            with self.subTest(bad=bad[:30]):
                self.assertFalse(score(bad, expected)["all_pass"])
        self.assertFalse(score(json.dumps({**expected, "extra": 1}), expected)["all_pass"])

    def test_continuation(self):
        prompt, expected = continuation(self.fixture)
        self.assertIn("add 17", prompt)
        self.assertEqual(expected["total"], self.fixture.expected["composition"]["total"] + 17)
        self.assertTrue(score(json.dumps(expected), expected)["all_pass"])
        self.assertFalse(score(json.dumps({**expected, "total": expected["total"] - 17}), expected)["all_pass"])

    def evidence(self):
        frozen = dict(
            prompt_sha256=self.fixture.prompt_sha256, serialized_sha256=sha("synthetic serialization"),
            tokenizer_sha256=sha("synthetic tokenizer"), template_sha256=sha("synthetic template"),
            count_semantics="full_serialized_input/v1", target=16384, planned_tokens=16384,
            context_limit=17000, output_reserve=512,
            marker_offsets={"early": 1638, "middle": 8192, "late": 14745},
        )
        receipt = {k: copy.deepcopy(frozen[k]) for k in (
            "prompt_sha256", "serialized_sha256", "tokenizer_sha256", "template_sha256",
            "count_semantics", "marker_offsets"
        )}
        receipt.update(backend_input_tokens=16384, source="backend_reported", truncated=False, admitted=True)
        return frozen, receipt

    def test_synthetic_occupancy_control(self):
        frozen, receipt = self.evidence()
        self.assertTrue(occupancy(frozen, receipt)["declared_evidence_pass"])

    def test_occupancy_refusals(self):
        for key, value in [
            ("backend_input_tokens", None), ("backend_input_tokens", True),
            ("backend_input_tokens", 16383), ("backend_input_tokens", 4096),
            ("source", "configured"), ("truncated", None), ("truncated", True),
            ("admitted", False), ("serialized_sha256", sha("wrong")),
            ("marker_offsets", {"early": 1, "middle": 2, "late": 3}),
        ]:
            frozen, receipt = self.evidence()
            receipt[key] = value
            with self.subTest(key=key, value=value):
                self.assertFalse(occupancy(frozen, receipt)["declared_evidence_pass"])
        frozen, receipt = self.evidence()
        frozen["context_limit"] = 16384
        self.assertFalse(occupancy(frozen, receipt)["declared_evidence_pass"])
        frozen, receipt = self.evidence()
        frozen["marker_offsets"]["early"] = 50
        receipt["marker_offsets"]["early"] = 50
        self.assertFalse(occupancy(frozen, receipt)["declared_evidence_pass"])


if __name__ == "__main__":
    unittest.main()
