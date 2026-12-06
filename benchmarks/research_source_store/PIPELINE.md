# Integrated research evidence pipeline

Implementation candidate for R01 (#25), combining #77 and #85. Both exact source heads are preserved as parents of the consolidation commit. The production validator now lives in `hermeslab/research/evidence.py`; the original benchmark entry point imports it instead of duplicating code.

## Trusted local usage

Use the source store from `hermeslab.research.source_store` and pass its open instance to `hermeslab.research.review_packet.prepare_review`:

```python
from hermeslab.research.source_store import SourceStore
from hermeslab.research.review_packet import prepare_review, packet_digest

with SourceStore(approved_local_database) as store:
    data = b"Synthetic fixture: method A improved accuracy."
    revision = store.put_source("s1", title="Synthetic fixture",
                               locator="fixture:s1", content=data,
                               access="quotable")
    store.put_excerpt("e1", source_id="s1", revision=revision,
                      start_byte=0, end_byte=len(data), locator="section 1")
    packet = prepare_review(
        store, [("s1", revision)],
        claims=[{"id": "c1", "text": "Method A improved accuracy.",
                 "kind": "literature", "supports": ["excerpt:e1"],
                 "contradicts": [], "uncertainty": "Synthetic, not empirical."}],
        reports=[{"id": "r1", "claim_ids": ["c1"],
                  "limitations": "Synthetic example only."}],
    )
    assert packet["summary"]["bundle_sha256"] == packet_digest(packet["bundle"])
    assert packet["packet_sha256"] == packet_digest({k: packet[k] for k in ("bundle", "summary")})
```

The adapter obtains the source/excerpt collections from a single SQLite read transaction, rechecks exact retained bytes, deep-copies caller-provided claims/reports/observations, validates references and returns a canonical bundle digest, metadata-only summary and a separate packet digest covering both bundle and complete summary. Invalid references refuse packet preparation. It has no independent source authenticity or scientific acceptance authority. By default no source excerpt text is included; explicit quote export still requires a quotable policy. Caller-provided claim text and source metadata may themselves be sensitive: no automatic publication or external transfer.

The summary retains the validator's unresolved provenance and semantic checks. The separate local-store verification section records only the matching retained source/excerpt bytes, not original artifact authenticity, retrieval rights, or whether an excerpt actually entails a claim. Experimental observations remain externally unverified until the E01 adapter is separately implemented. Returned objects are mutable. Consumers must recompute the bundle and full packet digests, compare them against independently retained expected digests, and verify the store evidence under trusted custody before relying on the packet. A caller that can replace both content and hashes is not authenticated; neither digest is a signature or a trusted timestamp.

## Validation and integration

```powershell
python -B -m unittest discover -s benchmarks/research_foundation -p "test_*.py" -v
python -B -m unittest discover -s benchmarks/research_source_store -p "test_*.py" -v
```

These suites exercise structural validation, real SQLite persistence/corruption handling, and end-to-end evidence packet assembly. No inference, external retrieval, candidate execution or canonical laptop work. Existing source PRs retain their original evidence. The lead should review the combined exact head and verify ancestry/CI before choosing whether to merge the consolidated PR instead of merging the originals separately. No merge authorization implied.

## Remaining work for Claude

- Independent source authenticity and original-artifact transformation provenance; authorized retrieval adapter and metadata/privacy review.
- E01 receipt adapter after ledger integrity changes #65/#71 and accepted receipt contract; no raw declared observation accepted as verified evidence.
- Research workflow adapter to existing Hermes tools and existing durable task authority, with approved local database location and retention policy.
- Independent semantic review and a bounded research reproduction pilot (#26) after R01/E01/E02 gates.

Do not introduce a second workflow executive or new persistence schema without an explicit migration decision.
