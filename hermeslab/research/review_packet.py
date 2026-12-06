"""Compose stored research evidence into a review packet, without accepting claims.

Only trusted local callers should invoke this adapter. No retrieval, inference,
report publication, evaluator execution or workflow-state mutation is performed.
"""
from copy import deepcopy
import hashlib
import json

from .evidence import SCHEMA, render_summary, validate
from .source_store import SourceStore


class ReviewPacketError(ValueError):
    """The supplied collections cannot produce a structurally valid review packet."""


def packet_digest(value):
    """Hash canonical UTF-8-independent JSON; binds the packet, not its authenticity."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()


def prepare_review(store, selections, *, claims, reports, observations=None,
                   include_quotable_text=False):
    """Return a validated bundle and metadata-only review summary.

    Sources and excerpts originate exclusively from one verified store snapshot;
    claims, reports and observations remain caller declarations. In particular,
    a source-store byte check does not authenticate an original publication.
    """
    if not isinstance(store, SourceStore):
        raise ReviewPacketError("an open SourceStore is required")
    if not isinstance(claims, list) or not claims or not isinstance(reports, list) or not reports:
        raise ReviewPacketError("at least one claim and report are required")
    if observations is not None and not isinstance(observations, list):
        raise ReviewPacketError("observations must be a list or None")
    collections = store.export_evidence(selections, include_quotable_text=include_quotable_text)
    bundle = {
        "schema": SCHEMA,
        **collections,
        "observations": deepcopy(observations) if observations is not None else [],
        "claims": deepcopy(claims),
        "reports": deepcopy(reports),
    }
    result = validate(bundle)
    if result["errors"]:
        # Do not echo untrusted data in exception text; detailed structural
        # diagnostics are available through the validator for authorized callers.
        raise ReviewPacketError("evidence bundle failed structural validation")
    summary = render_summary(bundle)
    summary["bundle_sha256"] = packet_digest(bundle)
    summary["local_store_verification"] = {
        "status": "local_bytes_verified",
        "source_revisions": [
            {"id": row["id"], "sha256": row["revision_sha256"]}
            for row in collections["sources"]
        ],
        "excerpts": [
            {"id": row["id"], "source_id": row["source_id"],
             "source_sha256": row["source_sha256"], "sha256": row["excerpt_sha256"]}
            for row in collections["excerpts"]
        ],
        "limitations": "Matches retained local bytes only; authenticity, entitlement and semantic support require independent review.",
    }
    packet = {"bundle": bundle, "summary": summary}
    return {**packet, "packet_sha256": packet_digest(packet)}
