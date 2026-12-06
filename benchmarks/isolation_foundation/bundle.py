"""Read-only binding of synthetic EXP-12 receipt bundles to external byte pins.

No evidence collection, host inspection, policy execution or approval.
Artifact names are logical keys in a byte map, never filesystem paths.
"""
import hashlib
import json
from evidence import EXPECT, Probe, Receipt, review

MAX_MANIFEST_BYTES = 65536
MAX_ARTIFACT_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024

def _sha(raw):
    return hashlib.sha256(raw).hexdigest()

def _object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key")
        out[key] = value
    return out

def _constant(value):
    raise ValueError("nonfinite JSON constant")

def _decode(raw, fields):
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
    if not isinstance(obj, dict) or set(obj) != set(fields):
        raise ValueError("unexpected JSON object fields")
    return obj

def _text(value):
    return isinstance(value, str) and 0 < len(value) <= 200 and bool(value.strip())

def _run(raw, role, artifacts, fixture, plan, execution_path, os_build):
    obj = _decode(raw, ("run_id", "tier", "fixture_sha256", "policy_sha256", "probes",
                        "cleanup_verified", "runtime_regressions_passed", "cleanup_sha256",
                        "regression_sha256", "limit_plan_sha256", "execution_path", "os_build"))
    if (obj["fixture_sha256"] != fixture or obj["limit_plan_sha256"] != plan
            or obj["execution_path"] != execution_path or obj["os_build"] != os_build):
        raise ValueError("receipt execution/fixture/limit binding mismatch")
    for field, suffix in (("policy_sha256", "policy"), ("cleanup_sha256", "cleanup"),
                          ("regression_sha256", "regression")):
        if obj[field] != _sha(artifacts[role + "." + suffix]):
            raise ValueError("receipt artifact mismatch: " + suffix)
    if not isinstance(obj["probes"], list) or len(obj["probes"]) > len(EXPECT):
        raise ValueError("invalid probe collection")
    probes = []
    for item in obj["probes"]:
        if not isinstance(item, dict) or set(item) != {
            "name", "outcome", "evidence_sha256", "independently_observed", "policy_denial_confirmed"
        }:
            raise ValueError("invalid probe object")
        name = item["name"]
        if not isinstance(name, str) or name not in EXPECT:
            raise ValueError("unknown probe")
        if item["evidence_sha256"] != _sha(artifacts[role + ".probe." + name]):
            raise ValueError("probe artifact mismatch")
        probes.append(Probe(**item))
    return Receipt(obj["run_id"], obj["tier"], obj["fixture_sha256"], obj["policy_sha256"],
                   tuple(probes), obj["cleanup_verified"], obj["runtime_regressions_passed"])

def review_bundle(manifest_raw, expected_manifest_sha256, artifacts):
    """Verify exact logical artifacts, matched context and declared outcome consistency.

    The external manifest hash must originate in trusted independent custody.
    A correct hash proves byte identity only, not what an artifact means.
    """
    if type(manifest_raw) is not bytes or not 0 < len(manifest_raw) <= MAX_MANIFEST_BYTES:
        raise ValueError("bounded manifest bytes required")
    if _sha(manifest_raw) != expected_manifest_sha256:
        raise ValueError("external manifest pin mismatch")
    m = _decode(manifest_raw, ("schema", "execution_path", "os_build", "roles", "artifacts"))
    if m["schema"] != "athena.exp12.bundle/1" or not _text(m["execution_path"]) or not _text(m["os_build"]):
        raise ValueError("invalid bundle context")
    if m["roles"] not in (["baseline"], ["baseline", "candidate"]):
        raise ValueError("invalid run roles")
    expected = {"fixture", "limit_plan"}
    for role in m["roles"]:
        expected.update(role + "." + key for key in ("receipt", "policy", "cleanup", "regression"))
        expected.update(role + ".probe." + name for name in EXPECT)
    if (not isinstance(m["artifacts"], dict) or not isinstance(artifacts, dict)
            or set(m["artifacts"]) != expected or set(artifacts) != expected):
        raise ValueError("missing or extra logical artifacts")
    if any(type(v) is not bytes or not 0 < len(v) <= MAX_ARTIFACT_BYTES for v in artifacts.values()):
        raise ValueError("bounded nonempty artifact bytes required")
    if sum(map(len, artifacts.values())) > MAX_TOTAL_BYTES:
        raise ValueError("aggregate artifact limit exceeded")
    for key in expected:
        if m["artifacts"][key] != _sha(artifacts[key]):
            raise ValueError("manifest artifact mismatch: " + key)
    fixture, plan = _sha(artifacts["fixture"]), _sha(artifacts["limit_plan"])
    runs = [_run(artifacts[role + ".receipt"], role, artifacts, fixture, plan,
                 m["execution_path"], m["os_build"]) for role in m["roles"]]
    result = review(*runs)
    return {
        "manifest_sha256": expected_manifest_sha256, "execution_path": m["execution_path"],
        "os_build": m["os_build"], "fixture_sha256": fixture, "limit_plan_sha256": plan,
        "run_ids": [r.run_id for r in runs], "status": result.status, "reasons": list(result.reasons),
        "evidence_scope": "exact supplied bytes and declared outcomes only",
        "isolation_proven": False, "execution_authorized": False,
        "unresolved": ["external manifest custody", "independent observer identity",
                       "artifact semantics and actual execution", "owner and Lead review"],
    }
