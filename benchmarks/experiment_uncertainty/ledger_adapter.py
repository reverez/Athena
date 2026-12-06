"""Bind paired uncertainty analysis to a completed, externally pinned E01 ledger.

Read-only; does not recover, open a writer lock, execute or authorize anything.
The caller owns provenance and custody of the externally supplied digest.
"""
import hashlib
import json
import re

from hermeslab.experiments import hashing, ledger
from paired import analyze

MAX_LEDGER_BYTES = 16 * 1024 * 1024
HEX = re.compile(r"[0-9a-f]{64}")

def _pin(s):
    return isinstance(s, str) and HEX.fullmatch(s) is not None

def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result

def _reject_constant(value):
    raise ValueError("nonfinite JSON constant")

def review_ledger(raw, expected_sha256, expected_spec_hash, metric, *, deterministic=False):
    """Return a descriptive analysis from the same bytes that were hashed.

    E01 currently runs baseline then candidate, not randomized paired order.
    No iid interval opt-in is exposed by this adapter. For a separately
    preregistered design, review the raw observations outside this adapter.
    """
    if not _pin(expected_sha256) or not _pin(expected_spec_hash):
        raise ValueError("external ledger/spec pins required")
    if type(raw) is not bytes or not raw or len(raw) > MAX_LEDGER_BYTES:
        raise ValueError("bounded nonempty ledger bytes required")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("ledger byte pin mismatch")
    if not raw.endswith(b"\n"):
        raise ValueError("ledger must have a complete final line")
    records = [json.loads(line.decode("utf-8"), object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
               for line in raw[:-1].split(b"\n")]
    if not records or any(not isinstance(r, dict) or type(r.get("seq")) is not int for r in records):
        raise ValueError("invalid ledger records")
    if ledger.verify_records(records):
        raise ValueError("ledger chain invalid")
    header, final = records[0], records[-1]
    if header.get("kind") != "header" or final.get("kind") != "final":
        raise ValueError("completed ledger required")
    if sum(r.get("kind") == "header" for r in records) != 1 or sum(
        r.get("kind") == "final" for r in records
    ) != 1:
        raise ValueError("ambiguous header or final")
    spec = header.get("spec")
    if not isinstance(spec, dict) or header.get("spec_hash") != expected_spec_hash or (
        hashing.json_hash(spec) != expected_spec_hash
    ):
        raise ValueError("spec pin mismatch")
    try:
        seeds = spec["seeds"]["reproduction"]
        evaluator = spec["evaluator"]["hash"]
        baseline = spec["baseline"]["hash"]
    except (KeyError, TypeError):
        raise ValueError("missing spec identity or reproduction seeds") from None
    if not _pin(evaluator) or not _pin(baseline) or header.get("evaluator_pin") != evaluator or (
        header.get("baseline_pin") != baseline
    ):
        raise ValueError("header tree pins mismatch")
    if final.get("evaluator_unchanged") is not True or final.get("evaluator_hash_final") != evaluator:
        raise ValueError("final evaluator pin mismatch")
    if final.get("decision") not in ("promote", "not-reproduced"):
        raise ValueError("no completed candidate reproduction to analyze")
    candidate = final.get("best")
    if not isinstance(candidate, str) or not candidate or candidate == "baseline":
        raise ValueError("final candidate missing")
    matching = [r for r in records if r.get("kind") == "reproduction"]
    if len(matching) != 1:
        raise ValueError("unique reproduction record required")
    reproduction = matching[0]
    kept = [r for r in records if r.get("kind") == "candidate" and r.get("candidate") == candidate
            and r.get("status") == "keep"]
    if len(kept) != 1 or not _pin(kept[0].get("tree_hash")) or kept[0]["seq"] >= reproduction["seq"]:
        raise ValueError("unique retained candidate identity required")
    if reproduction.get("candidate") != candidate or reproduction.get("seeds") != seeds:
        raise ValueError("reproduction candidate/seeds mismatch")
    if type(reproduction.get("passed")) is not bool or reproduction["passed"] != (final["decision"] == "promote"):
        raise ValueError("reproduction/final decision mismatch")
    starts = [r for r in records if r.get("kind") == "evaluation-start"]
    if any(type(r.get("evaluation")) is not int or r["evaluation"] != i
           for i, r in enumerate(starts, 1)) or type(final.get("evaluations")) is not int or final["evaluations"] != len(starts):
        raise ValueError("evaluation reservation accounting mismatch")
    used = set()
    for collection, label, tree in (
        ("baseline_repeats", "repro-baseline", baseline),
        ("repeats", "repro-" + candidate, kept[0]["tree_hash"]),
    ):
        reps = reproduction.get(collection)
        if not isinstance(reps, list):
            raise ValueError("invalid reproduction repeat collection")
        for rep in reps:
            if not isinstance(rep, dict):
                raise ValueError("invalid repeat")
            # Failed/tampered repeats may not have a result ordinal; they are
            # retained as failures by analyze, never counted as successes.
            if rep.get("status") != "ok":
                continue
            ordinal = rep.get("evaluation")
            if type(ordinal) is not int or not 1 <= ordinal <= len(starts) or ordinal in used:
                raise ValueError("missing or duplicate successful repeat reservation")
            used.add(ordinal)
            start = starts[ordinal - 1]
            if (start.get("label") != label or start.get("tree_hash") != tree
                    or type(start.get("seed")) is not int or start["seed"] != rep.get("seed")
                    or not kept[0]["seq"] < start["seq"] < reproduction["seq"]):
                raise ValueError("successful repeat reservation mismatch")
            if (type(rep.get("returncode")) is not int or rep["returncode"] != 0
                    or rep.get("timed_out") is not False
                    or any(rep.get(key) != tree for key in ("candidate_hash_before", "candidate_hash_after"))
                    or any(rep.get(key) != evaluator for key in ("evaluator_hash_before", "evaluator_hash_after"))):
                raise ValueError("successful repeat execution or tree pin mismatch")
    result = analyze(reproduction, seeds, metric, deterministic=deterministic)
    return {"ledger_sha256": expected_sha256, "spec_sha256": expected_spec_hash,
            "ledger_head": final["hash"], "candidate": candidate,
            "candidate_tree_sha256": kept[0]["tree_hash"],
            "reproduction_seq": reproduction["seq"], "analysis": result,
            "evidence_scope": "pinned ledger structure only; evaluator output authenticity not established"}
