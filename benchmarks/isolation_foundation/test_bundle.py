import hashlib
import json
import unittest
from evidence import EXPECT
from bundle import review_bundle

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def encode(obj):
    return json.dumps(obj, sort_keys=True).encode("utf-8")

def fixture(candidate=True):
    roles = ["baseline", "candidate"] if candidate else ["baseline"]
    artifacts = {"fixture": b"synthetic fixture", "limit_plan": b"synthetic limits"}
    for role in roles:
        for key in ("policy", "cleanup", "regression"):
            artifacts[role + "." + key] = (role + key).encode()
        probes = []
        for name, expected in EXPECT.items():
            key = role + ".probe." + name
            artifacts[key] = key.encode()
            outcome = "allowed" if role == "baseline" else expected
            probes.append({"name": name, "outcome": outcome, "evidence_sha256": sha(artifacts[key]),
                           "independently_observed": True, "policy_denial_confirmed": outcome == "denied"})
        receipt = {"run_id": role, "tier": "T0" if role == "baseline" else "T2",
                   "fixture_sha256": sha(artifacts["fixture"]),
                   "policy_sha256": sha(artifacts[role + ".policy"]),
                   "cleanup_sha256": sha(artifacts[role + ".cleanup"]),
                   "regression_sha256": sha(artifacts[role + ".regression"]),
                   "limit_plan_sha256": sha(artifacts["limit_plan"]),
                   "execution_path": "stub-path", "os_build": "stub-build",
                   "cleanup_verified": True, "runtime_regressions_passed": True, "probes": probes}
        artifacts[role + ".receipt"] = encode(receipt)
    return roles, artifacts

def manifest(roles, artifacts):
    raw = encode({"schema": "athena.exp12.bundle/1", "execution_path": "stub-path",
                  "os_build": "stub-build", "roles": roles,
                  "artifacts": {k: sha(v) for k, v in artifacts.items()}})
    return raw, sha(raw)

def invoke(roles, artifacts):
    return review_bundle(*manifest(roles, artifacts), artifacts)

class TestBundle(unittest.TestCase):
    def test_matched_bundle_not_approval(self):
        roles, a = fixture()
        result = invoke(roles, a)
        self.assertEqual(result["status"], "eligible_for_independent_review")
        self.assertFalse(result["isolation_proven"])
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(result["run_ids"], roles)

    def test_baseline_only(self):
        self.assertEqual(invoke(*fixture(False))["status"], "T0_observation_only")

    def test_external_manifest_and_artifact_tamper(self):
        roles, a = fixture()
        raw, pin = manifest(roles, a)
        with self.assertRaisesRegex(ValueError, "manifest pin"):
            review_bundle(raw + b" ", pin, a)
        a["candidate.probe.profile_read"] += b" changed"
        with self.assertRaisesRegex(ValueError, "artifact mismatch"):
            review_bundle(raw, pin, a)

    def test_resealed_outer_manifest_still_needs_receipt_pin(self):
        roles, a = fixture()
        a["candidate.probe.profile_read"] += b" changed"
        with self.assertRaisesRegex(ValueError, "probe artifact"):
            invoke(roles, a)
        roles, a = fixture()
        a["candidate.cleanup"] += b" changed"
        with self.assertRaisesRegex(ValueError, "receipt artifact"):
            invoke(roles, a)

    def test_missing_extra_and_empty_artifacts(self):
        for name in ("fixture", "candidate.policy", "baseline.probe.outside_write"):
            roles, a = fixture()
            del a[name]
            with self.assertRaises(ValueError):
                invoke(roles, a)
        roles, a = fixture()
        a["extra"] = b"extra"
        with self.assertRaises(ValueError):
            invoke(roles, a)
        roles, a = fixture()
        a["fixture"] = b""
        with self.assertRaises(ValueError):
            invoke(roles, a)

    def test_context_and_run_identity(self):
        for patch in ({"execution_path": "other"}, {"os_build": "other"},
                      {"limit_plan_sha256": "0" * 64}, {"run_id": "baseline"}):
            roles, a = fixture()
            receipt = json.loads(a["candidate.receipt"])
            receipt.update(patch)
            a["candidate.receipt"] = encode(receipt)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                invoke(roles, a)

    def test_failure_preserved(self):
        roles, a = fixture()
        receipt = json.loads(a["candidate.receipt"])
        receipt["cleanup_verified"] = False
        a["candidate.receipt"] = encode(receipt)
        self.assertEqual(invoke(roles, a)["status"], "insufficient_or_failed")

    def test_duplicate_json_key(self):
        roles, a = fixture()
        a["candidate.receipt"] = a["candidate.receipt"].replace(b'"tier": "T2"', b'"tier": "T2", "tier": "T2"')
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            invoke(roles, a)

if __name__ == "__main__":
    unittest.main()
