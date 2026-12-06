import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hermeslab import context, tasks
from delivery import review_delivery, runtime_digest_for_inventory
from taskpack import PackError, pack_digest, sha
from test_taskpack import fixture, private_ref
from test_draft import mapped


def example():
    pack, base = fixture()
    candidate = base | {"docs/example.md": b"Revised example\n"}
    options = dict(expected_pack_sha256=pack_digest(pack),
                   allowed_source_paths=list(base),
                   allowed_writable_paths=pack["writable_paths"],
                   allowed_check_ids=pack["public_check_ids"],
                   private_reference=private_ref(pack))
    draft = mapped(pack, base)["draft"]
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        for directory, values in (("base", base), ("candidate", candidate)):
            for name, raw in values.items():
                p = root / directory / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(raw)
        patch, changes = context.diff(root / "base", root / "candidate")
        runtime_pin = tasks.candidate_digest(root / "candidate")
    verdict = {"all_passed": True, "returncode": 0,
               "sha256": options["private_reference"]["evaluator_sha256"],
               "candidate_sha256": runtime_pin}
    artifacts = {"changes.patch": patch.encode(),
                 "changed-files.json": json.dumps(changes).encode(),
                 "independent-result.json": json.dumps(verdict).encode()}
    kwargs = dict(pack_options=options, draft=draft,
                  expected_draft_sha256=pack_digest(draft),
                  expected_candidate_inventory_sha256=pack_digest({k: sha(v) for k, v in candidate.items()}),
                  runtime_candidate_sha256=runtime_pin, artifacts=artifacts,
                  artifact_pins={k: sha(v) for k, v in artifacts.items()})
    return pack, base, candidate, kwargs


class DeliveryTests(unittest.TestCase):
    def test_actual_diff_format_and_no_authority(self):
        p, b, c, kw = example()
        result = review_delivery(p, b, c, **kw)
        self.assertEqual(result["changed_paths"], ["docs/example.md"])
        self.assertFalse(result["promotion_authorized"])
        self.assertEqual(result["status"], "delivery_review_required")
        kw["artifacts"]["changes.patch"] = kw["artifacts"]["changes.patch"].replace(b"\n", b"\r\n")
        kw["artifact_pins"]["changes.patch"] = sha(kw["artifacts"]["changes.patch"])
        self.assertFalse(review_delivery(p, b, c, **kw)["promotion_authorized"])

    def test_artifact_tampering_even_with_new_hash(self):
        for name, raw in (("changes.patch", b"fake patch"),
                          ("changed-files.json", b"[]"),
                          ("independent-result.json", b'{"all_passed":true}')):
            p, b, c, kw = example()
            kw["artifacts"][name] = raw
            with self.assertRaises(PackError):
                review_delivery(p, b, c, **kw)
            kw["artifact_pins"][name] = sha(raw)
            with self.assertRaises(PackError):
                review_delivery(p, b, c, **kw)

    def test_inventory_and_scope(self):
        for changes in ({"utils/helper.py": b"outside scope\n"},
                        {"extra.py": b"x\n"}, {"docs/example.md": b"no trailing newline"}):
            p, b, c, kw = example()
            c.update(changes)
            kw["expected_candidate_inventory_sha256"] = pack_digest({k: sha(v) for k,v in c.items()})
            with self.assertRaises(PackError):
                review_delivery(p, b, c, **kw)

    def test_candidate_and_draft_pins(self):
        p, b, c, kw = example()
        for key in ("expected_draft_sha256", "expected_candidate_inventory_sha256",
                    "runtime_candidate_sha256"):
            with self.assertRaises(PackError):
                review_delivery(p, b, c, **(kw | {key: "a"*64}))

    def test_coherent_wrong_runtime_and_verifier_pin(self):
        p, b, c, kw = example()
        wrong = sha(b"another candidate")
        kw["runtime_candidate_sha256"] = wrong
        verdict = json.loads(kw["artifacts"]["independent-result.json"])
        verdict["candidate_sha256"] = wrong
        raw = json.dumps(verdict).encode()
        kw["artifacts"]["independent-result.json"] = raw
        kw["artifact_pins"]["independent-result.json"] = sha(raw)
        with self.assertRaisesRegex(PackError, "runtime candidate digest"):
            review_delivery(p, b, c, **kw)

    def test_native_component_order_matches_actual_runtime(self):
        # POSIX lexical string sort differs from component sort for
        # alpha.md vs alpha/nested.md; case differs on Windows as well.
        values = {"alpha.md": b"one\n", "alpha/nested.md": b"two\n",
                  "Zulu.md": b"three\n", "Beta/Example.py": b"four\n",
                  "beta-other.md": b"five\n"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name, raw in values.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
            self.assertEqual(runtime_digest_for_inventory(values), tasks.candidate_digest(root))
            values["alpha.md"] = b"changed\n"
            self.assertNotEqual(runtime_digest_for_inventory(values), tasks.candidate_digest(root))

    def test_failed_or_wrong_verifier(self):
        for change in ({"all_passed": False}, {"returncode": True},
                       {"sha256": "a"*64}, {"candidate_sha256": "b"*64}):
            p, b, c, kw = example()
            result = json.loads(kw["artifacts"]["independent-result.json"])
            raw = json.dumps(result | change).encode()
            kw["artifacts"]["independent-result.json"] = raw
            kw["artifact_pins"]["independent-result.json"] = sha(raw)
            with self.assertRaises(PackError):
                review_delivery(p, b, c, **kw)


if __name__ == "__main__":
    unittest.main()
