"""Design-only synthetic review of fixed-budget search summaries.

No optimizer, candidate execution, promotion, filesystem access or inference.
All pins, gate verdicts and costs are declared by the fixture producer; actual
ledger integrity and evaluator independence require separate verification.
"""
import re
from statistics import median

SHA = re.compile(r"[a-f0-9]{64}")
STRATEGIES = ("sequential", "tree", "evolutionary")
COSTS = ("evaluations", "wall_ms", "inference_requests")
PIN_FIELDS = ("baseline_sha256", "evaluator_sha256", "scope_sha256", "conditions_sha256")
PLAN_FIELDS = {*PIN_FIELDS, "search_seeds", "fresh_seeds", "budget", "direction",
               "min_gain_bps", "baseline_fresh"}
ARM_FIELDS = {*PIN_FIELDS, "strategy", "search_seeds", "fresh_seeds", "budget",
              "complete", "spent", "attempts", "final"}
FINAL_FIELDS = {"candidate_sha256", "fresh_scores", "gates_pass", "receipt_sha256"}
ATTEMPT_FIELDS = {"candidate_sha256", "parent_sha256", "outcome", "receipt_sha256"}


class Invalid(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Invalid(message)


def pin(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def number(value, minimum=0):
    return type(value) is int and minimum <= value <= 10**12


def exact(value, fields):
    return isinstance(value, dict) and set(value) == fields


def seeds(value):
    return (isinstance(value, list) and bool(value)
            and all(number(x) for x in value) and len(set(value)) == len(value))


def costs(value, *, positive=False):
    return exact(value, set(COSTS)) and all(
        number(value[k], int(positive and k != "inference_requests")) for k in COSTS)


def scores(value, count):
    # Positive integer units avoid undefined percentage gains and float NaN.
    return isinstance(value, list) and len(value) == count and all(number(x, 1) for x in value)


def assess(plan, arms):
    """Compare only complete, matched, in-budget synthetic summaries."""
    require(exact(plan, PLAN_FIELDS), "invalid plan fields")
    require(all(pin(plan[k]) for k in PIN_FIELDS), "invalid plan pins")
    require(seeds(plan["search_seeds"]) and seeds(plan["fresh_seeds"]), "invalid seeds")
    require(not set(plan["search_seeds"]) & set(plan["fresh_seeds"]), "fresh seeds overlap")
    require(costs(plan["budget"], positive=True), "invalid budget")
    require(plan["direction"] in ("minimize", "maximize"), "invalid direction")
    require(number(plan["min_gain_bps"], 1), "invalid gain threshold")
    require(scores(plan["baseline_fresh"], len(plan["fresh_seeds"])), "invalid baseline scores")
    require(isinstance(arms, list), "invalid arms")
    by_strategy = {}
    for arm in arms:
        require(exact(arm, ARM_FIELDS), "invalid arm fields")
        strategy = arm["strategy"]
        require(strategy in STRATEGIES and strategy not in by_strategy, "unknown or duplicate strategy")
        for k in (*PIN_FIELDS, "search_seeds", "fresh_seeds", "budget"):
            require(arm[k] == plan[k], "unmatched " + k)
        require(type(arm["complete"]) is bool and costs(arm["spent"]), "invalid completion/cost")
        require(isinstance(arm["attempts"], list), "invalid attempts")
        seen = {plan["baseline_sha256"]}
        eligible = set()
        for row in arm["attempts"]:
            require(exact(row, ATTEMPT_FIELDS), "invalid attempt")
            require(all(pin(row[k]) for k in ("candidate_sha256", "parent_sha256", "receipt_sha256")),
                    "invalid attempt pins")
            require(row["candidate_sha256"] not in seen and row["parent_sha256"] in seen,
                    "duplicate candidate or missing parent")
            require(row["outcome"] in ("pass", "fail", "crash", "invalid"), "invalid attempt outcome")
            seen.add(row["candidate_sha256"])
            if row["outcome"] == "pass":
                eligible.add(row["candidate_sha256"])
        require(arm["spent"]["evaluations"] >= len(arm["attempts"]), "unaccounted attempt cost")
        final = arm["final"]
        if final is not None:
            require(exact(final, FINAL_FIELDS), "invalid final fields")
            require(pin(final["candidate_sha256"]) and final["candidate_sha256"] in eligible,
                    "final must reference a passing search candidate")
            require(pin(final["receipt_sha256"]) and type(final["gates_pass"]) is bool, "invalid final receipt")
            require(scores(final["fresh_scores"], len(plan["fresh_seeds"])), "invalid fresh scores")
            require(arm["spent"]["evaluations"] >= len(arm["attempts"]) + len(plan["fresh_seeds"]),
                    "unaccounted reproduction cost")
        by_strategy[strategy] = arm
    if set(by_strategy) != set(STRATEGIES):
        return {"status": "incomplete_no_comparison", "missing": sorted(set(STRATEGIES) - set(by_strategy))}
    summaries = {}
    baseline = median(plan["baseline_fresh"])
    sign = 1 if plan["direction"] == "maximize" else -1
    for strategy in STRATEGIES:
        arm = by_strategy[strategy]
        breach = any(arm["spent"][k] > plan["budget"][k] for k in COSTS)
        final = arm["final"]
        valid = final is not None and final["gates_pass"] and not breach and arm["complete"]
        score = median(final["fresh_scores"]) if valid else None
        gain = sign * (score - baseline) * 10000 / baseline if score is not None else None
        summaries[strategy] = {"spent": dict(arm["spent"]), "attempts": len(arm["attempts"]),
                               "failures": sum(r["outcome"] != "pass" for r in arm["attempts"]),
                               "budget_breach": breach, "complete": arm["complete"],
                               "fresh_median": score, "gain_bps": gain}
    if any(not v["complete"] or v["budget_breach"] for v in summaries.values()):
        return {"status": "incomplete_or_overbudget_no_comparison", "arms": summaries}
    sequential = summaries["sequential"]["fresh_median"]
    # If sequential has no valid improvement, compare against the original baseline.
    reference = baseline if sequential is None else (
        max(baseline, sequential) if sign == 1 else min(baseline, sequential))
    eligible = []
    for strategy in ("tree", "evolutionary"):
        v = summaries[strategy]
        if v["fresh_median"] is not None:
            delta = sign * (v["fresh_median"] - reference) * 10000 / reference
            if delta >= plan["min_gain_bps"] and v["gain_bps"] >= plan["min_gain_bps"]:
                eligible.append(strategy)
    return {"status": "synthetic_review_only", "arms": summaries,
            "eligible_for_further_review": eligible,
            "promotion_authorized": False}
