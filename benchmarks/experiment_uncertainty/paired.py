"""Read-only paired fresh-seed analysis for the E02 reproduction record.

The caller must verify ledger/receipt identity, independence and the study design.
This module neither executes candidates nor recommends promotion.
"""
from fractions import Fraction
from math import comb, isfinite
from statistics import median

MAX_SEEDS = 1000

def _metric(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0

def _rank_interval(values, confidence):
    """Conservative two-sided distribution-free interval for population median.

    Conditional on independent identically distributed seed-level differences.
    Ties may make coverage conservative. Return no finite interval when even
    the outermost order statistics cannot attain requested coverage.
    """
    n = len(values)
    if not n:
        return None, 0.0
    ordered = sorted(values)
    tail = 0
    best = None
    max_coverage = Fraction(0)
    for k in range(1, (n + 1) // 2 + 1):
        tail += comb(n, k - 1)
        coverage = 1 - Fraction(2 * tail, 2 ** n)
        if k == 1:
            max_coverage = coverage
        if coverage < confidence:
            break
        best = (ordered[k - 1], ordered[n - k], float(coverage))
    if best is None:
        return None, float(max_coverage)
    return {"lower": best[0], "upper": best[1],
            "guaranteed_coverage": best[2]}, float(max_coverage)

def _index(rows, seeds):
    if not isinstance(rows, list):
        raise ValueError("repeat list required")
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("malformed repeat")
        seed = row.get("seed")
        if type(seed) is not int or seed not in seeds or seed in result:
            raise ValueError("unexpected or duplicate seed")
        result[seed] = row
    return result

def analyze(reproduction, expected_seeds, metric, *, deterministic=False,
            iid_seed_design=False, confidence=Fraction(95, 100)):
    """Use only explicitly paired fresh seeds; positive difference favors candidate.

    For timing the unit is the seed, not each internal trajectory or measurement.
    iid_seed_design is an explicit external assumption, false by default.
    """
    if not isinstance(expected_seeds, (tuple, list)) or not 1 <= len(expected_seeds) <= MAX_SEEDS:
        raise ValueError("bounded expected seed list required")
    if any(type(s) is not int for s in expected_seeds) or len(set(expected_seeds)) != len(expected_seeds):
        raise ValueError("unique integer seeds required")
    if type(deterministic) is not bool or type(iid_seed_design) is not bool:
        raise ValueError("analysis flags must be bool")
    if not isinstance(confidence, Fraction) or not 0 < confidence < 1:
        raise ValueError("confidence must be Fraction in (0, 1)")
    if not isinstance(metric, str) or not metric.strip():
        raise ValueError("metric name required")
    if not isinstance(reproduction, dict) or reproduction.get("kind") != "reproduction":
        raise ValueError("reproduction ledger record required")
    seed_set = set(expected_seeds)
    base = _index(reproduction.get("baseline_repeats"), seed_set)
    cand = _index(reproduction.get("repeats"), seed_set)
    pairs, excluded = [], []
    for seed in expected_seeds:
        reasons = []
        vals = []
        for label, row in (("baseline", base.get(seed)), ("candidate", cand.get(seed))):
            if row is None:
                reasons.append(label + ": missing")
            elif row.get("status") != "ok" or row.get("gates_passed") is not True:
                reasons.append(label + ": failed or unverified gates")
            else:
                metrics = row.get("metrics")
                val = metrics.get(metric) if isinstance(metrics, dict) else None
                if not _metric(val):
                    reasons.append(label + ": invalid metric")
                else:
                    vals.append(val)
        if reasons:
            excluded.append({"seed": seed, "reasons": reasons})
        else:
            delta = vals[0] - vals[1]
            if not isfinite(delta):
                raise ValueError("nonfinite difference")
            pairs.append({"seed": seed, "baseline": vals[0], "candidate": vals[1],
                          "baseline_minus_candidate": delta})
    out = {"metric": metric, "scheduled_pairs": len(expected_seeds), "valid_pairs": len(pairs),
           "pairs": pairs, "excluded": excluded, "median_difference": None,
           "interval": None, "max_finite_coverage": None, "requested_confidence": float(confidence)}
    if excluded or reproduction.get("passed") is not True:
        out["status"] = "incomplete_or_failed_reproduction"
        return out
    differences = [p["baseline_minus_candidate"] for p in pairs]
    out["median_difference"] = median(differences)
    if deterministic:
        out["status"] = "deterministic_observations_only"
    elif not iid_seed_design:
        out["status"] = "descriptive_only_design_unverified"
    else:
        out["interval"], out["max_finite_coverage"] = _rank_interval(differences, confidence)
        out["status"] = "conditional_interval" if out["interval"] else "insufficient_independent_pairs"
    return out
