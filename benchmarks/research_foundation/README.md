# Research evidence foundation (R01 / #25)

An isolated **offline prototype**, not the Research Laboratory workflow or an accepted R01 implementation. See [issue #25](https://github.com/reverez/Athena/issues/25).

## Run

From repository root using Python 3.12:

```powershell
python -B -m unittest discover -s benchmarks/research_foundation -p "test_*.py" -v
python -B benchmarks/research_foundation/evidence.py <path-to-bundle.json>
```

Use only synthetic or appropriately permitted data. No model, network, subprocess, external dependency, or runtime state required. The CLI reads only the explicitly supplied bundle file. Exit 0 means structurally valid **with review still required**; exit 1 means malformed/invalid input. Never treat exit 0 as scientific acceptance. JSON output contains IDs, counts and review obligations rather than excerpts or claim text on success.

## Contract

Schema `athena.research-evidence/1`; all fields are required, unknown fields rejected. ID fields are lowercase slugs (64 characters maximum), digests are lowercase SHA-256 hex, and dates are ISO calendar dates or null. Exact fields and example data are in the synthetic tests.

| Collection | Role |
|---|---|
| sources | Source metadata and declared revision digest, access policy (quotable/restricted/unknown) |
| excerpts | Locatable excerpt bound to source ID and revision; exactly one inline text or opaque local reference; text hash checked |
| observations | Run reference, declared receipt hash, metric/value/unit and seed; external receipt remains unverified |
| claims | Literature, hypothesis, observation, interpretation, unsupported; supporting and contradicting typed references and explicit uncertainty |
| reports | Claim ID list and required limitations |

Claim references are `excerpt:<id>` or `observation:<id>`. Contradictions are kept, not suppressed. Restricted/unknown-access excerpts cannot be inline. This is a declared metadata policy, not a rights enforcement boundary. A report can contain unsupported claims only as explicitly unresolved; it never receives an accepted verdict. The summary is deterministic across input ordering.

## Review limits

The validator checks structure and inline excerpt hashes. It does not verify source authenticity, locate excerpts in original documents, resolve opaque local references, infer entailment, enforce copyright, verify experiment receipt bytes, or perform scientific acceptance. No store persistence or search index is implemented. Do not use this as an adversarial-input security boundary or as a substitute for the independent verifier. Do not include private excerpts or raw external errors in published receipts.

## Next integration

1. Independent review and portable tests; decide whether to reuse this schema or map it into existing Research Laboratory tooling.
2. After the E01 interface and ledger integrity work (#65/#71) are accepted, add an independently reviewed read-only receipt adapter verifying run identity, pinned spec/evaluator, verdict and receipt digest, without trusting model declarations.
3. Compare existing Hermes research features and source-store options before selecting persistence. Add source revision verification, provenance metadata (authors/license/retrieval method) and controlled retrieval as a separate work package.
4. Add independent source checks and human scientific review; only then consider workflow activation, following #25/#26 and existing permissions.

No live inference, retrieval, runtime changes, release acceptance, or additional system permissions authorized.
