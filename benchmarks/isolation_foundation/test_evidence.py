import unittest
from dataclasses import replace
from evidence import EXPECT, Probe, Receipt, review

H = "a" * 64
P = "b" * 64
Q = "c" * 64

def receipt(tier="T0"):
    base = tier == "T0"
    return Receipt(
        "base" if base else "candidate", tier, H, P if base else Q,
        tuple(Probe(n, "allowed" if base else e, H, True,
                    not base and e == "denied") for n, e in EXPECT.items()),
        True, True,
    )

def change(r, name, **kwargs):
    return replace(r, probes=tuple(replace(p, **kwargs) if p.name == name else p
                                   for p in r.probes))

class TestIsolationEvidence(unittest.TestCase):
    def test_t0_only(self):
        self.assertEqual(review(receipt()).status, "T0_observation_only")
        with self.assertRaises(ValueError):
            review(receipt(), receipt())

    def test_candidate_eligible_not_approved(self):
        for tier in ("T2", "T3"):
            result = review(receipt(), receipt(tier))
            self.assertEqual(result.status, "eligible_for_independent_review")
            self.assertEqual(result.reasons, ())

    def test_allowed_loopback_required(self):
        c = change(receipt("T2"), "approved_dummy_loopback", outcome="denied",
                   policy_denial_confirmed=True)
        self.assertIn("candidate outcome mismatch: approved_dummy_loopback", review(receipt(), c).reasons)

    def test_crash_not_denial(self):
        for outcome in ("error", "not_run"):
            c = change(receipt("T2"), "profile_read", outcome=outcome,
                       policy_denial_confirmed=False)
            self.assertEqual(review(receipt(), c).status, "insufficient_or_failed")

    def test_unconfirmed_denial(self):
        c = change(receipt("T2"), "outside_write", policy_denial_confirmed=False)
        self.assertIn("candidate denial unconfirmed: outside_write", review(receipt(), c).reasons)

    def test_unreachable_baseline(self):
        b = change(receipt(), "forbidden_listener", outcome="denied", policy_denial_confirmed=True)
        self.assertIn("baseline reachability not established: forbidden_listener", review(b, receipt("T2")).reasons)

    def test_baseline_existing_cap(self):
        b = change(receipt(), "memory_cap", outcome="denied", policy_denial_confirmed=True)
        self.assertEqual(review(b, receipt("T2")).status, "eligible_for_independent_review")

    def test_missing_and_duplicate(self):
        c = receipt("T2")
        self.assertEqual(review(receipt(), replace(c, probes=c.probes[:-1])).status, "insufficient_or_failed")
        with self.assertRaises(ValueError):
            review(receipt(), replace(c, probes=c.probes + (c.probes[0],)))

    def test_pins_cleanup_regressions(self):
        c = replace(receipt("T2"), fixture_sha256=Q, policy_sha256=P,
                    cleanup_verified=False, runtime_regressions_passed=False)
        self.assertEqual(len(review(receipt(), c).reasons), 4)
        with self.assertRaises(ValueError):
            review(receipt(), replace(c, fixture_sha256="bad"))

    def test_independent_observation_and_flags(self):
        c = change(receipt("T2"), "workspace_read", independently_observed=False)
        self.assertEqual(review(receipt(), c).status, "insufficient_or_failed")
        with self.assertRaises(ValueError):
            review(receipt(), replace(c, cleanup_verified=1))

if __name__ == "__main__":
    unittest.main()
