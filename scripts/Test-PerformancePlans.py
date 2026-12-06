"""Offline checks for the inference-performance experiment plans (benchmarks/resource-matrix/plan-*-perf-*.json).

Never launches an engine or takes the lease. Each plan must be accepted by the argument rules that
Run-ResourceMatrix.py and Invoke-StrataThroughput.py apply, declare that it is not authorized to run,
change exactly one variable inside each group and keep the arms of each condition balanced (ABBA-style
order, equal counts). A drift check fails if the launcher's own validation patterns change, so the
copies below cannot silently go stale.

    python -B scripts/Test-PerformancePlans.py
"""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLANS = sorted((ROOT / "benchmarks" / "resource-matrix").glob("plan-*-perf-*.json"))
LAUNCHER = ROOT / "scripts" / "Invoke-StrataThroughput.py"

# Copied from Invoke-StrataThroughput.py; test_launcher_patterns_unchanged guards the copies.
ENGINE_SET_RE = r"(STRATA_[A-Z0-9_]+|[a-z][a-z0-9-]+)=[A-Za-z0-9_.:,-]+"
TAG_RE = r"[a-z0-9][a-z0-9-]{0,30}"
MODES = {"off", "dflash2"}
SUITES = {"throughput", "hermes", "hermes-multifile", "retrieval", "repair", "primary", "primary-batch"}
KV = {"int8", "q4_0", "k8v4"}
VARIANTS = {"terminal-only", "terminal-lean", "file-tools"}
ARM_KEYS = {"id", "group", "mode", "context", "suite", "task", "ram_budget_gib", "kv", "hermes_variant",
            "engine_set", "tag", "max_runtime_s", "settle_s"}
# Keys that define a condition; id/group/tag/max_runtime_s/settle_s do not.
CONDITION_KEYS = ("mode", "context", "suite", "task", "ram_budget_gib", "kv", "hermes_variant", "engine_set")
# Research switches that write route dumps or traces are excluded until their output size is bounded.
FORBIDDEN_SETTINGS = ("STRATA_ROUTE_DUMP", "STRATA_ROUTE_STATS", "STRATA_TRACE_ADAPT", "STRATA_KV_GROW",
                      "STRATA_ADAPT_OVERLAP", "conversation-cache-mib", "resident-budget-gib")


def condition(arm):
    return tuple((k, tuple(arm[k]) if isinstance(arm.get(k), list) else arm.get(k)) for k in CONDITION_KEYS)


class PlanTests(unittest.TestCase):
    def test_plans_exist(self):
        self.assertGreaterEqual(len(PLANS), 1)

    def test_launcher_patterns_unchanged(self):
        source = LAUNCHER.read_text(encoding="utf-8")
        self.assertIn(f'r"{ENGINE_SET_RE}"', source)
        self.assertIn(f'r"{TAG_RE}"', source)
        for suite in SUITES:
            self.assertIn(f'"{suite}"', source)

    def test_each_plan(self):
        for path in PLANS:
            with self.subTest(plan=path.name):
                self.check_plan(path, json.loads(path.read_text(encoding="utf-8")))

    def check_plan(self, path, plan):
        self.assertIn("NOT AUTHORIZED TO RUN", plan.get("status", ""))
        for key in ("created", "purpose", "controls", "arms"):
            self.assertIn(key, plan)
        ids = [a["id"] for a in plan["arms"]]
        self.assertEqual(len(ids), len(set(ids)), "arm ids must be unique")
        groups = {}
        for arm in plan["arms"]:
            self.check_arm(arm)
            groups.setdefault(arm["group"], []).append(arm)
        for name, arms in groups.items():
            conditions = [condition(a) for a in arms]
            distinct = list(dict.fromkeys(conditions))
            self.assertEqual(len(distinct), 2, f"{name}: compare exactly two conditions")
            a, b = dict(distinct[0]), dict(distinct[1])
            varied = [k for k in CONDITION_KEYS if a[k] != b[k]]
            self.assertEqual(len(varied), 1, f"{name}: exactly one variable may change, got {varied}")
            counts = [conditions.count(c) for c in distinct]
            self.assertEqual(counts[0], counts[1], f"{name}: unbalanced repeats {counts}")
            self.assertGreaterEqual(counts[0], 2, f"{name}: at least two arms per condition")
            first, last = conditions[0], conditions[-1]
            if counts[0] == 2:
                self.assertEqual(first, last, f"{name}: ABBA order expected")
            same_engine = {a.get("max_runtime_s") for a in arms}
            self.assertEqual(len(same_engine), 1, f"{name}: runtime cap must match across arms")

    def check_arm(self, arm):
        self.assertLessEqual(set(arm), ARM_KEYS, f"{arm['id']}: unknown keys")
        self.assertIn(arm.get("mode", "dflash2"), MODES)
        self.assertIn(arm["suite"], SUITES)
        self.assertIsInstance(arm["context"], int)
        self.assertIn(arm["context"], (4096, 16384, 32768, 65536), "only contexts with accepted preflight")
        if arm["suite"] == "hermes-multifile":
            self.assertTrue((ROOT / "benchmarks" / "multifile" / arm["task"]).is_dir(), arm["task"])
        self.assertNotIn(arm["suite"], ("primary", "primary-batch"), "primary suites need --prior")
        if "kv" in arm:
            self.assertIn(arm["kv"], KV)
        if "hermes_variant" in arm:
            self.assertIn(arm["hermes_variant"], VARIANTS)
        budget = arm.get("ram_budget_gib")
        if budget is not None:
            self.assertIsInstance(budget, int)
            self.assertTrue(1 <= budget <= 10)
        self.assertTrue(0 < arm.get("max_runtime_s", 1800) <= 1800)
        sets = arm.get("engine_set", [])
        for item in sets:
            self.assertRegex(item, rf"^{ENGINE_SET_RE}$")
            self.assertFalse(item.startswith(FORBIDDEN_SETTINGS), f"{arm['id']}: {item} is excluded")
        if sets:
            self.assertRegex(arm.get("tag", ""), rf"^{TAG_RE}$")


class CheckerTests(unittest.TestCase):
    """The checker itself rejects the mistakes it exists to catch."""

    def plan(self, arms):
        return {"created": "x", "status": "NOT AUTHORIZED TO RUN", "purpose": "x", "controls": "x", "arms": arms}

    def arm(self, i, **kw):
        a = {"id": i, "group": "g", "mode": "dflash2", "context": 65536, "suite": "repair", "ram_budget_gib": 4,
             "max_runtime_s": 1800}
        a.update(kw)
        return a

    def fails(self, plan):
        with self.assertRaises(AssertionError):
            PlanTests("test_each_plan").check_plan(Path("synthetic.json"), plan)

    def test_valid_abba(self):
        PlanTests("test_each_plan").check_plan(Path("synthetic.json"), self.plan(
            [self.arm("a"), self.arm("b", mode="off"), self.arm("c", mode="off"), self.arm("d")]))

    def test_two_variables(self):
        self.fails(self.plan([self.arm("a"), self.arm("b", mode="off", context=32768),
                              self.arm("c", mode="off", context=32768), self.arm("d")]))

    def test_unbalanced(self):
        self.fails(self.plan([self.arm("a"), self.arm("b", mode="off"), self.arm("c", mode="off"),
                              self.arm("d", mode="off")]))

    def test_not_abba(self):
        self.fails(self.plan([self.arm("a"), self.arm("b"), self.arm("c", mode="off"), self.arm("d", mode="off")]))

    def test_missing_authorization_notice(self):
        p = self.plan([self.arm("a"), self.arm("b", mode="off"), self.arm("c", mode="off"), self.arm("d")])
        p["status"] = "ready"
        self.fails(p)

    def test_forbidden_setting(self):
        self.fails(self.plan([self.arm("a"), self.arm("b", engine_set=["STRATA_ROUTE_DUMP=1"], tag="dump"),
                              self.arm("c", engine_set=["STRATA_ROUTE_DUMP=1"], tag="dump"), self.arm("d")]))

    def test_engine_set_needs_tag(self):
        self.fails(self.plan([self.arm("a"), self.arm("b", engine_set=["STRATA_DECODE_TIMING=1"]),
                              self.arm("c", engine_set=["STRATA_DECODE_TIMING=1"]), self.arm("d")]))

    def test_unknown_key(self):
        self.fails(self.plan([self.arm("a", repeats=3), self.arm("b", mode="off"), self.arm("c", mode="off"),
                              self.arm("d")]))


if __name__ == "__main__":
    result = unittest.main(argv=[sys.argv[0], "-v"], exit=False).result
    raise SystemExit(0 if result.wasSuccessful() else 1)
