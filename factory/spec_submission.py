"""Read-only consistency guard at the proposed G1 submission boundary."""
import hashlib
import json
import re

from .spec_review import prepare_review, DOCS

SHA = re.compile(r"[0-9a-f]{64}")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def _pin(value):
    if type(value) is not str or not SHA.fullmatch(value):
        raise ValueError("invalid external digest")
    return value


def check_submission(*, requirements_bytes, documents, registration, coverage,
                     proposed_draft, verifier_bytes, capture, expected):
    """Rebuild review packet and check independently retained pins.

    capture is the trusted caller's already-completed #97-compatible inventory
    observation from the proposed source root. No path opens or state writes.
    The caller must establish real custody, quiescence and authorization;
    pin consistency is not permission to submit or execute.
    """
    if type(expected) is not dict or set(expected) != {
            "packet_sha256", "draft_sha256", "inventory_sha256", "verifier_sha256"}:
        raise ValueError("invalid expected pin set")
    for value in expected.values():
        _pin(value)
    packet = prepare_review(requirements_bytes=requirements_bytes,
                            documents=documents, registration=registration,
                            coverage=coverage)
    if packet["packet_sha256"] != expected["packet_sha256"]:
        raise ValueError("reviewed packet drift")
    if packet["draft_sha256"] != expected["draft_sha256"]:
        raise ValueError("reviewed draft pin mismatch")
    if type(proposed_draft) is not dict or _canonical(proposed_draft) != _canonical(packet["draft"]):
        raise ValueError("proposed submission differs from reviewed draft")
    if type(verifier_bytes) is not bytes or not 0 < len(verifier_bytes) <= 1048576:
        raise ValueError("bounded independent verifier bytes required")
    if _sha(verifier_bytes) != expected["verifier_sha256"]:
        raise ValueError("independent verifier drift")
    if type(capture) is not dict or set(capture) != {
            "inventory", "inventory_sha256", "files", "bytes", "capture_passes"}:
        raise ValueError("invalid trusted inventory capture")
    inv = capture["inventory"]
    if (type(inv) is not dict or not 0 < len(inv) <= 10000
            or type(capture["files"]) is not int or capture["files"] != len(inv)
            or type(capture["capture_passes"]) is not int or capture["capture_passes"] != 2
            or type(capture["bytes"]) is not int or capture["bytes"] < 0):
        raise ValueError("invalid inventory metadata")
    if any(type(path) is not str or not path for path in inv):
        raise ValueError("invalid inventory path")
    for value in inv.values():
        _pin(value)
    # Same sorted path/hash pair encoding as #97 manifest_digest. The trusted
    # capture provider owns full path grammar, alias checks and completeness.
    observed_pin = _sha(_canonical(sorted(inv.items())))
    if observed_pin != capture["inventory_sha256"] or observed_pin != expected["inventory_sha256"]:
        raise ValueError("source inventory drift or inconsistent digest")
    prefix = registration["spec_prefix"]
    for name in DOCS:
        path = f"{prefix}/{name}" if prefix else name
        if inv.get(path) != packet["document_sha256"][name]:
            raise ValueError("reviewed documents differ from source inventory")
    return {
        "schema": "athena.factory-submission-binding/1",
        "status": "review_required",
        "submission_authorized": False,
        "pins": dict(expected),
        "draft": packet["draft"],
        "limitations": "Declared snapshot consistency only; actual root, verifier custody, atomic copy/create, approval and runtime gates remain external.",
    }
