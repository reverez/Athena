import copy
import hashlib
import json
import unittest

from review import review


def h(s):
    return hashlib.sha256(s.encode()).hexdigest()


def fixture():
    plan = {"model": "synthetic-model", "engine": "inferssd", "context": 65536,
            "model_sha256": h("model"), "git_commit": "a" * 40,
            "runtime_files": {"scripts/Measure-Qwen36Prefill.py": h("script")},
            "prompt_sha256": [h("prompt0"), h("prompt1")],
            "large_mib": 8192, "small_mib": 1582}
    arms = [{"code": c, "label": l, "host_budget_mib": b}
            for c, l, b in (("A", "large", 8192), ("B", "small", 1582), ("A", "large", 8192))]
    rec = {"model": plan["model"], "engine": "inferssd", "context": 65536,
           "order": "ABA", "plan": arms, "status": "completed", "exit_code": 0,
           "cleanup_ok": True, "lease_released": True, "cleanup": {"ok": True},
           "model_identity": {"ok": True, "pinned_sha256": plan["model_sha256"]},
           "runtime": {"git_commit": plan["git_commit"], "git_dirty": False,
                       "files": plan["runtime_files"]},
           "method": {"prompts_sha256": plan["prompt_sha256"], "output_tokens": 16,
                      "thinking": False, "cache_prompt": False}, "arms": []}
    for i, arm in enumerate(arms):
        budget = arm["host_budget_mib"]
        requests = [{"index": j, "prompt_sha256": plan["prompt_sha256"][j],
                     "prompt_n": 5000 + j, "prompt_ms": (1000, 2000, 1200)[i] + j,
                     "wall_s": (2, 3, 2.2)[i], "system_read_gib": (1, 2, 1)[i]}
                    for j in range(2)]
        rec["arms"].append(dict(arm, index=i, status="done", requests=requests,
                               admission={"requested_mib": budget, "selected_mib": budget},
                               engine_cleanup={"ok": True}))
    return plan, copy.deepcopy(rec)


def checked(plan, rec):
    raw = json.dumps(rec).encode()
    return review(raw, receipt_sha256=hashlib.sha256(raw).hexdigest(), frozen=plan)


class ReceiptTests(unittest.TestCase):
    def test_descriptive_aba(self):
        p, r = fixture()
        report = checked(p, r)
        self.assertEqual(report["status"], "consistent_receipt_descriptive_only")
        self.assertFalse(report["promotion_authorized"])
        metric = report["comparison"][0]["prompt_ms"]
        self.assertEqual(metric["a_mean"], 1100)
        self.assertEqual(metric["b_minus_a_mean"], 900)
        self.assertEqual(metric["a_repeat_delta"], 200)

    def test_receipt_bytes(self):
        p, r = fixture()
        raw = json.dumps(r).encode()
        self.assertIsNone(review(raw+b" ", receipt_sha256=hashlib.sha256(raw).hexdigest(),
                                 frozen=p)["comparison"])
        duplicate = b'{"status":"completed","status":"failed"}'
        self.assertIsNone(review(duplicate, receipt_sha256=hashlib.sha256(duplicate).hexdigest(),
                                 frozen=p)["comparison"])

    def test_failure_and_missing_arms(self):
        for field, value in (("status", "partial"), ("cleanup_ok", False),
                             ("lease_released", None), ("arms", []), ("exit_code", True)):
            p, r = fixture()
            r[field] = value
            self.assertIsNone(checked(p, r)["comparison"])

    def test_model_and_runtime_identity(self):
        p, r = fixture()
        r["model_identity"]["pinned_sha256"] = h("other")
        self.assertIsNone(checked(p, r)["comparison"])
        p, r = fixture()
        r["runtime"]["git_dirty"] = True
        self.assertIsNone(checked(p, r)["comparison"])

    def test_method_and_order(self):
        p, r = fixture()
        r["method"]["cache_prompt"] = True
        self.assertIsNone(checked(p, r)["comparison"])
        p, r = fixture()
        r["arms"].reverse()
        self.assertIsNone(checked(p, r)["comparison"])

    def test_prompt_pins_and_actual_counts(self):
        for field, value in (("prompt_sha256", h("other")), ("prompt_n", 4999),
                             ("prompt_ms", float("nan")), ("wall_s", True)):
            p, r = fixture()
            r["arms"][1]["requests"][0][field] = value
            self.assertIsNone(checked(p, r)["comparison"])

    def test_admission_and_cleanup(self):
        p, r = fixture()
        r["arms"][1]["admission"]["selected_mib"] = 1024
        self.assertIsNone(checked(p, r)["comparison"])
        p, r = fixture()
        r["arms"][2]["engine_cleanup"]["ok"] = False
        self.assertIsNone(checked(p, r)["comparison"])

    def test_zero_reads_have_no_relative_ratio(self):
        p, r = fixture()
        for arm in r["arms"]:
            for req in arm["requests"]:
                req["system_read_gib"] = 0
        self.assertIsNone(checked(p, r)["comparison"][0]["system_read_gib"]["b_relative_to_a_pct"])


if __name__ == "__main__":
    unittest.main()
