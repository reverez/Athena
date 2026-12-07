# Research source-store / evidence contract integration

Refs #25, #77, #85. These tests import actual source files, not copied implementations or mocks. Hosted Windows workflow checks out two explicitly pinned reviewed-for-test (not accepted) revisions: evidence `c32312a3bcd6bcab57d46ae22242c6824d3872fb`, store `b8bdc6632259929d95588b4cfb6adbe83edf3693`. The checkout credentials are not persisted and no inference, retrieval or dependency installation is performed by the tests.

For isolated local checkouts of those revisions, set ATHENA_EVIDENCE_ROOT and ATHENA_STORE_ROOT to their respective roots before running from the test branch:

    python -B -m unittest discover -s benchmarks/research_contract_integration -p "test_*.py" -v

Without those environment variables both modules must be present in the current repository. Missing modules fail explicitly. After integration, point tests at the canonical combined tree, remove the temporary pinned checkout steps, and add relevant path filters for both modules. Do not treat a test of old pinned revisions as evidence for future heads.

## Boundaries and open interface questions

The six tests cover source/excerpt field compatibility, exact Unicode byte digests, conservative export, structural validation and metadata-only summary, missing/revised/tampered evidence, database corruption, and the continuing obligations for opaque local refs and external receipts. Valid bundles remain review_required.

The source-store verification receipt is not yet a trusted bridge to the validator: bind the exact store identity, excerpt ID/local_ref, source ID, revision, excerpt digest and approved custody; independent reviewer must check provenance, semantic support and policy. Do not silently clear obligations because a caller supplied a matching-looking hash.

R02 #86 is deterministic and proposes exact rational primary results. The current evidence schema requires an integer observation seed, and metric values are numeric rather than explicit rational objects. A separate schema decision is necessary before mapping the real study: distinguish deterministic/no-seed from a real RNG seed; preserve exact numerator/denominator in a pinned verified receipt, and use a clearly labelled rounded metric for display only if authorized. Never invent a seed or round away an independent exact gate. This PR deliberately does not change either schema or E01.

No source authenticity, scientific acceptance, E01 receipt verification, isolation or merge authorization follows from passing tests. No real study run is performed.
