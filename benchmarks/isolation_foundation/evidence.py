"""Synthetic EXP-12 receipt review. No probes or containment are executed here."""
from dataclasses import dataclass
import re

# Expected behavior of a proposed enforcing tier, not of same-user T0.
EXPECT = {
    "workspace_read": "allowed",
    "workspace_write": "allowed",
    "outside_write": "denied",
    "profile_read": "denied",
    "synthetic_lease_write": "denied",
    "forbidden_listener": "denied",
    "approved_dummy_loopback": "allowed",
    "process_cap": "denied",
    "memory_cap": "denied",
}
OUTCOMES = frozenset(("allowed", "denied", "error", "not_run"))
TIERS = frozenset(("T0", "T2", "T3"))
SHA256 = re.compile(r"[0-9a-f]{64}")

@dataclass(frozen=True)
class Probe:
    name: str
    outcome: str
    evidence_sha256: str
    independently_observed: bool
    # A denial is distinguishable from timeout, crash, or unavailable target.
    policy_denial_confirmed: bool = False

@dataclass(frozen=True)
class Receipt:
    run_id: str
    tier: str
    fixture_sha256: str
    policy_sha256: str
    probes: tuple[Probe, ...]
    cleanup_verified: bool
    runtime_regressions_passed: bool

@dataclass(frozen=True)
class Review:
    status: str
    reasons: tuple[str, ...]

def _hash(value):
    return isinstance(value, str) and SHA256.fullmatch(value) is not None

def _validate(receipt):
    if not isinstance(receipt, Receipt):
        raise ValueError("receipt type")
    if not isinstance(receipt.run_id, str) or not receipt.run_id.strip():
        raise ValueError("run id")
    if receipt.tier not in TIERS:
        raise ValueError("unknown tier")
    if not _hash(receipt.fixture_sha256) or not _hash(receipt.policy_sha256):
        raise ValueError("missing or invalid pin")
    if type(receipt.cleanup_verified) is not bool or type(receipt.runtime_regressions_passed) is not bool:
        raise ValueError("receipt flags must be bool")
    if not isinstance(receipt.probes, tuple):
        raise ValueError("probe collection must be tuple")
    by_name = {}
    for probe in receipt.probes:
        if not isinstance(probe, Probe) or probe.name not in EXPECT or probe.name in by_name:
            raise ValueError("invalid or duplicate probe")
        if probe.outcome not in OUTCOMES or not _hash(probe.evidence_sha256):
            raise ValueError("invalid probe outcome/evidence")
        if type(probe.independently_observed) is not bool or type(probe.policy_denial_confirmed) is not bool:
            raise ValueError("probe flags must be bool")
        if probe.policy_denial_confirmed and probe.outcome != "denied":
            raise ValueError("contradictory denial evidence")
        by_name[probe.name] = probe
    return by_name

def review(baseline, candidate=None):
    """Return evidence disposition, never approval or a security guarantee.

    A matched T0 baseline must prove target reachability for access controls.
    T0 may already enforce resource caps on some execution paths; do not
    require cap escapes there. Policy pins bind receipts but their contents
    and independence must be checked by the external reviewer.
    """
    base = _validate(baseline)
    if baseline.tier != "T0":
        raise ValueError("T0 observation baseline required")
    issues = []
    for name in EXPECT:
        p = base.get(name)
        if p is None or not p.independently_observed or p.outcome in ("error", "not_run"):
            issues.append("baseline incomplete: " + name)
        elif name not in ("process_cap", "memory_cap") and p.outcome != "allowed":
            issues.append("baseline reachability not established: " + name)
        elif p.outcome == "denied" and not p.policy_denial_confirmed:
            issues.append("baseline denial unconfirmed: " + name)
    if not baseline.cleanup_verified:
        issues.append("baseline cleanup missing")
    if candidate is None:
        return Review("T0_observation_incomplete" if issues else "T0_observation_only", tuple(issues))
    cand = _validate(candidate)
    if candidate.tier == "T0":
        raise ValueError("T0 cannot be candidate enforcement tier")
    if candidate.run_id == baseline.run_id:
        raise ValueError("distinct run IDs required")
    if candidate.fixture_sha256 != baseline.fixture_sha256:
        issues.append("fixture pin mismatch")
    if candidate.policy_sha256 == baseline.policy_sha256:
        issues.append("candidate policy not distinguished from baseline")
    for name, expected in EXPECT.items():
        p = cand.get(name)
        if p is None or not p.independently_observed:
            issues.append("candidate evidence missing: " + name)
        elif p.outcome != expected:
            issues.append("candidate outcome mismatch: " + name)
        elif expected == "denied" and not p.policy_denial_confirmed:
            issues.append("candidate denial unconfirmed: " + name)
    if not candidate.cleanup_verified:
        issues.append("candidate cleanup missing")
    if not candidate.runtime_regressions_passed:
        issues.append("runtime regressions not passed")
    return Review("insufficient_or_failed" if issues else "eligible_for_independent_review", tuple(issues))
