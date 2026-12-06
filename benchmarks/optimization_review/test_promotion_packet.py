import copy
import unittest

from promotion_packet import digest, review_packet
from test_review import h


def example():
    plan = {"baseline_sha256": h("baseline"), "evaluator_sha256": h("evaluator"),
            "spec_sha256": h("spec"), "rollback_sha256": h("rollback"),
            "allowed_paths": ["fixtures/optimization/solver.py"],
            "budget": {"evaluations": 10, "wall_ms": 10000, "inference_requests": 0}}
    packet = {k: v for k, v in plan.items() if k.endswith("_sha256")}
    packet.update(plan_sha256=digest(plan), candidate_sha256=h("candidate"), scope_sha256=digest(sorted(plan["allowed_paths"])),
                  changes=list(plan["allowed_paths"]), spent={"evaluations": 9, "wall_ms": 9000, "inference_requests": 0},
                  regression_pass=True, reproduction_pass=True, cleanup_clear=True,
                  rollback_rehearsed=True, recovery_state="settled",
                  regression_receipt_sha256=h("regression"), reproduction_receipt_sha256=h("reproduction"),
                  reviewer_id="reviewer")
    return plan, packet, decision_for(packet)


def decision_for(packet):
    return {"packet_sha256": digest(packet), "baseline_sha256": packet["baseline_sha256"],
            "candidate_sha256": packet["candidate_sha256"], "scope_sha256": packet["scope_sha256"],
            "decision": "approve_for_review", "owner_id": "owner"}


def check(plan, packet, decision, current=None):
    return review_packet(plan, packet, decision,
                         current_baseline_sha256=plan["baseline_sha256"] if current is None else current)


class PromotionPacketTests(unittest.TestCase):
    def test_consistent_packet_never_authorizes(self):
        p, k, d = example()
        before = copy.deepcopy((p, k, d))
        r = check(p, k, d)
        self.assertEqual(r["status"], "consistent_declarations_review_required")
        self.assertFalse(r["promotion_authorized"])
        self.assertEqual(before, (p, k, d))

    def test_stale_baseline(self):
        p, k, d = example()
        self.assertIn("stale_baseline", check(p, k, d, h("new-main"))["blockers"])

    def test_changed_packet_requires_fresh_decision(self):
        p, k, d = example()
        for field, value in (("candidate_sha256", h("new-candidate")),
                             ("regression_receipt_sha256", h("new-receipt"))):
            changed = dict(k, **{field: value})
            self.assertIn("decision_packet_mismatch", check(p, changed, d)["blockers"])

    def test_forbidden_and_outside_scope(self):
        for path in ("hermeslab/runner.py", "fixtures/optimization/../solver.py",
                     "fixtures/optimization/tests/test_x.py", "fixtures/optimization/NUL.txt",
                     "fixtures/optimization/solver.py:stream", "fixtures/optimization/SOLVER.py"):
            p, k, _ = example()
            k["changes"] = [path]
            self.assertEqual(check(p, k, decision_for(k))["status"], "blocked")

    def test_scope_collision_and_scope_pin(self):
        p, k, d = example()
        p["allowed_paths"].append("fixtures/optimization/SOLVER.py")
        self.assertIn("invalid_scope", check(p, k, d)["blockers"])
        p, k, _ = example()
        k["scope_sha256"] = h("different")
        self.assertIn("scope_digest_mismatch", check(p, k, decision_for(k))["blockers"])

    def test_gate_and_recovery_failures(self):
        for field in ("regression_pass", "reproduction_pass", "cleanup_clear", "rollback_rehearsed"):
            p, k, _ = example()
            k[field] = 1
            self.assertIn("not_verified:" + field, check(p, k, decision_for(k))["blockers"])
        for state in ("interrupted", "pending", "recovery-blocked"):
            p, k, _ = example()
            k["recovery_state"] = state
            self.assertIn("recovery_unresolved", check(p, k, decision_for(k))["blockers"])

    def test_budget_and_pins(self):
        p, k, _ = example()
        k["spent"]["wall_ms"] = 10001
        self.assertIn("budget_exceeded", check(p, k, decision_for(k))["blockers"])
        p, k, _ = example()
        k["evaluator_sha256"] = h("wrong")
        self.assertIn("pin_mismatch:evaluator_sha256", check(p, k, decision_for(k))["blockers"])

    def test_plan_change_invalidates_packet(self):
        p, k, d = example()
        p["budget"]["wall_ms"] += 1
        self.assertIn("plan_digest_mismatch", check(p, k, d)["blockers"])

    def test_missing_rejected_or_self_declared_decision(self):
        p, k, d = example()
        for bad in (None, dict(d, decision="reject"), dict(d, owner_id=k["reviewer_id"]),
                    dict(d, candidate_sha256=h("other"))):
            self.assertEqual(check(p, k, bad)["status"], "blocked")
            self.assertFalse(check(p, k, bad)["promotion_authorized"])


if __name__ == "__main__":
    unittest.main()
