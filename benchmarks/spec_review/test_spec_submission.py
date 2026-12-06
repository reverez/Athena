import hashlib
import json
import unittest

from factory.spec_review import prepare_review
from factory.spec_submission import check_submission
from test_spec_review import fixture


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def capture_of(inv):
    raw = json.dumps(sorted(inv.items()), ensure_ascii=True,
                     separators=(",", ":")).encode("ascii")
    return {"inventory": inv, "inventory_sha256": sha(raw),
            "files": len(inv), "bytes": 1000, "capture_passes": 2}


def inputs():
    args = fixture()
    packet = prepare_review(**args)
    prefix = args["registration"]["spec_prefix"]
    inv = {f"{prefix}/{name}": sha(raw) for name, raw in args["documents"].items()}
    inv["src/count.py"] = sha(b"starting source")
    capture = capture_of(inv)
    verifier = b"# independently reviewed fixture\n"
    expected = {"packet_sha256": packet["packet_sha256"],
                "draft_sha256": packet["draft_sha256"],
                "inventory_sha256": capture["inventory_sha256"],
                "verifier_sha256": sha(verifier)}
    return args | {"proposed_draft": packet["draft"], "capture": capture,
                   "verifier_bytes": verifier, "expected": expected}


class SubmissionBindingTests(unittest.TestCase):
    def test_review_only_binding(self):
        args = inputs()
        result = check_submission(**args)
        self.assertFalse(result["submission_authorized"])
        self.assertEqual(result["draft"], args["proposed_draft"])
        self.assertEqual(result["pins"], args["expected"])

    def test_mutated_draft_and_extra_acceptance(self):
        for changes in ({"mode": "autonomous"}, {"acceptance": []},
                        {"permissions": {"network": True}}):
            args = inputs()
            args["proposed_draft"].update(changes)
            with self.assertRaises(ValueError):
                check_submission(**args)

    def test_current_document_change(self):
        args = inputs()
        args["documents"]["spec.md"] += b"\n"
        with self.assertRaises(ValueError):
            check_submission(**args)

    def test_wrong_verifier(self):
        args = inputs()
        args["verifier_bytes"] += b"changed"
        with self.assertRaises(ValueError):
            check_submission(**args)

    def test_inventory_content_drift(self):
        args = inputs()
        args["capture"]["inventory"]["src/count.py"] = "f"*64
        with self.assertRaises(ValueError):
            check_submission(**args)
        args["capture"] = capture_of(args["capture"]["inventory"])
        with self.assertRaises(ValueError):
            check_submission(**args)

    def test_document_inventory_mismatch_even_if_pinned(self):
        args = inputs()
        key = args["registration"]["spec_prefix"] + "/spec.md"
        args["capture"]["inventory"][key] = "f"*64
        args["capture"] = capture_of(args["capture"]["inventory"])
        args["expected"]["inventory_sha256"] = args["capture"]["inventory_sha256"]
        with self.assertRaises(ValueError):
            check_submission(**args)

    def test_invalid_capture_or_pin(self):
        for key, value in (("capture_passes", True), ("files", 0), ("bytes", -1)):
            args = inputs()
            args["capture"][key] = value
            with self.assertRaises(ValueError):
                check_submission(**args)
        args = inputs()
        args["expected"]["packet_sha256"] = "not-a-digest"
        with self.assertRaises(ValueError):
            check_submission(**args)


if __name__ == "__main__":
    unittest.main()
