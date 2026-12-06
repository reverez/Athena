"""Offline research evidence contract prototype. No I/O except CLI JSON input/output.

Structural validity is not source authenticity, semantic entailment or scientific
acceptance. External receipt and source hashes are declarations until independently
verified. Never interpret locators as paths or fetch them.
"""
import argparse
import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path

SCHEMA = "athena.research-evidence/1"
ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
SHA = re.compile(r"[0-9a-f]{64}")
KINDS = ("literature", "hypothesis", "observation", "interpretation", "unsupported")
FIELDS = {
    "sources": {"id", "title", "locator", "published", "retrieved", "revision_sha256", "access"},
    "excerpts": {"id", "source_id", "source_sha256", "locator", "text", "local_ref", "excerpt_sha256"},
    "observations": {"id", "run_id", "receipt_sha256", "metric", "value", "unit", "seed"},
    "claims": {"id", "text", "kind", "supports", "contradicts", "uncertainty"},
    "reports": {"id", "claim_ids", "limitations"},
}


def nonempty(x):
    return isinstance(x, str) and bool(x.strip())


def match(pattern, x):
    return isinstance(x, str) and pattern.fullmatch(x) is not None


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def valid_date(x):
    if x is None:
        return True
    if not isinstance(x, str):
        return False
    try:
        return date.fromisoformat(x).isoformat() == x
    except ValueError:
        return False


def validate(bundle):
    """Return deterministic errors and unresolved review obligations, never acceptance."""
    errors, unresolved = [], []
    if not isinstance(bundle, dict):
        return {"errors": ["bundle must be an object"], "unresolved": []}
    if set(bundle) != {"schema", *FIELDS} or bundle.get("schema") != SCHEMA:
        return {"errors": ["invalid schema or top-level fields"], "unresolved": []}
    index = {}
    for section, fields in FIELDS.items():
        index[section] = {}
        rows = bundle[section]
        if not isinstance(rows, list):
            errors.append(f"{section}: expected list")
            continue
        for i, row in enumerate(rows):
            label = f"{section}[{i}]"
            if not isinstance(row, dict) or set(row) != fields:
                errors.append(f"{label}: invalid fields")
                continue
            key = row["id"]
            if not match(ID, key) or key in index[section]:
                errors.append(f"{label}: invalid or duplicate id")
                continue
            index[section][key] = row

    def problem(section, key, message):
        errors.append(f"{section}/{key}: {message}")

    def strings(row, keys, section, key):
        for field in keys:
            if not nonempty(row[field]):
                problem(section, key, f"{field} must be nonempty text")

    for key, row in index["sources"].items():
        strings(row, ("title", "locator"), "sources", key)
        if not match(SHA, row["revision_sha256"]):
            problem("sources", key, "invalid revision digest")
        if row["access"] not in ("quotable", "restricted", "unknown"):
            problem("sources", key, "invalid access policy")
        for field in ("published", "retrieved"):
            if not valid_date(row[field]):
                problem("sources", key, f"invalid {field} date")
        if row["published"] is None:
            unresolved.append(f"sources/{key}: publication date unknown")
        if row["retrieved"] is None:
            unresolved.append(f"sources/{key}: retrieval date unknown")
        unresolved.append(f"sources/{key}: source revision/authenticity not independently verified")

    for key, row in index["excerpts"].items():
        strings(row, ("locator",), "excerpts", key)
        source_id = row["source_id"]
        source = index["sources"].get(source_id) if match(ID, source_id) else None
        if source is None:
            problem("excerpts", key, "unknown source")
        elif row["source_sha256"] != source["revision_sha256"]:
            problem("excerpts", key, "source revision mismatch")
        if not match(SHA, row["source_sha256"]) or not match(SHA, row["excerpt_sha256"]):
            problem("excerpts", key, "invalid digest")
        text, ref = row["text"], row["local_ref"]
        if not ((nonempty(text) and ref is None) or (text is None and nonempty(ref))):
            problem("excerpts", key, "exactly one of text or opaque local_ref is required")
        if nonempty(text):
            if source is not None and source["access"] != "quotable":
                problem("excerpts", key, "inline excerpt not authorized by access policy")
            if sha256(text) != row["excerpt_sha256"]:
                problem("excerpts", key, "inline excerpt digest mismatch")
        elif nonempty(ref):
            unresolved.append(f"excerpts/{key}: local excerpt content not verified")

    for key, row in index["observations"].items():
        strings(row, ("run_id", "metric", "unit"), "observations", key)
        if not match(SHA, row["receipt_sha256"]):
            problem("observations", key, "invalid receipt digest")
        val = row["value"]
        # Reject bool, nonfinite float and unbounded integer-to-float conversion.
        if type(val) not in (float, int) or (isinstance(val, float) and not math.isfinite(val)):
            problem("observations", key, "value must be a finite number")
        if type(row["seed"]) is not int:
            problem("observations", key, "seed must be an integer")
        unresolved.append(f"observations/{key}: external receipt not independently verified")

    evidence = {"excerpt": index["excerpts"], "observation": index["observations"]}

    def refs(section, key, field, values, namespaces):
        if not isinstance(values, list):
            problem(section, key, f"{field}: expected list")
            return set()
        seen = set()
        for ref in values:
            if not isinstance(ref, str) or ref.count(":") != 1:
                problem(section, key, f"{field}: invalid evidence reference")
                continue
            kind, target = ref.split(":")
            if kind not in namespaces or target not in namespaces[kind]:
                problem(section, key, f"{field}: dangling reference {ref}")
                continue
            if ref in seen:
                problem(section, key, f"{field}: duplicate reference {ref}")
            seen.add(ref)
        return seen

    for key, row in index["claims"].items():
        strings(row, ("text", "uncertainty"), "claims", key)
        kind = row["kind"]
        if kind not in KINDS:
            problem("claims", key, "invalid claim kind")
        support = refs("claims", key, "supports", row["supports"], evidence)
        contradiction = refs("claims", key, "contradicts", row["contradicts"], evidence)
        if support & contradiction:
            problem("claims", key, "same reference supports and contradicts")
        if kind == "literature" and not any(r.startswith("excerpt:") for r in support):
            problem("claims", key, "literature claim requires excerpt support")
        if kind == "observation" and not any(r.startswith("observation:") for r in support):
            problem("claims", key, "observation claim requires observation support")
        if kind == "interpretation" and not support:
            problem("claims", key, "interpretation requires support")
        if kind == "unsupported" and support:
            problem("claims", key, "unsupported claim cannot declare support")
        if kind in ("hypothesis", "unsupported"):
            unresolved.append(f"claims/{key}: {kind} remains unverified")
        else:
            unresolved.append(f"claims/{key}: semantic support requires independent review")
        if contradiction:
            unresolved.append(f"claims/{key}: contradictory evidence requires review")

    for key, row in index["reports"].items():
        strings(row, ("limitations",), "reports", key)
        ids = row["claim_ids"]
        if not isinstance(ids, list) or not ids:
            problem("reports", key, "claim_ids must be a nonempty list")
            continue
        seen = set()
        for cid in ids:
            if not match(ID, cid) or cid not in index["claims"]:
                problem("reports", key, "unknown claim id")
            elif cid in seen:
                problem("reports", key, "duplicate claim id")
            else:
                seen.add(cid)

    return {"errors": sorted(errors), "unresolved": sorted(set(unresolved))}


def render_summary(bundle):
    """Deterministic metadata-only output; refuse structurally invalid bundles."""
    verdict = validate(bundle)
    if verdict["errors"]:
        raise ValueError("structurally invalid evidence bundle")
    return {
        "schema": SCHEMA,
        "status": "review_required",
        "counts": {k: len(bundle[k]) for k in FIELDS},
        "reports": [
            {"id": r["id"], "claim_ids": sorted(r["claim_ids"])}
            for r in sorted(bundle["reports"], key=lambda r: r["id"])
        ],
        "unresolved": verdict["unresolved"],
    }


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    try:
        bundle = json.loads(args.bundle.read_text(encoding="utf-8"),
                            object_pairs_hook=strict_object, parse_constant=reject_constant)
        result = validate(bundle)
        print(json.dumps(result if result["errors"] else render_summary(bundle),
                         sort_keys=True, ensure_ascii=True, indent=2))
        return 1 if result["errors"] else 0
    except (OSError, ValueError, UnicodeError, RecursionError) as exc:
        print(json.dumps({"errors": [str(exc)]}, ensure_ascii=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
