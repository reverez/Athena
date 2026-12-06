# Local Research Laboratory source store (R01 / #25)

This is an executable implementation candidate, not just a design. It provides local persistence and byte-level excerpt verification for trusted callers. It does not retrieve external sources, verify publication authenticity, interpret citations, verify experiment receipts, or complete R01.

## Usage

Python 3.12 standard library only. Choose an approved local directory outside Git; do not commit a source database or its SQLite sidecars. The caller must have permission to retain the bytes and metadata, including restricted material. The store creates the file but not its parent directory.

```python
from hermeslab.research.source_store import SourceStore

content = "Synthetic example: evidence.\n".encode("utf-8")
with SourceStore(approved_database_path) as store:
    revision = store.put_source(
        "example", title="Synthetic example", locator="fixture:example",
        retrieved="2026-12-06", access="quotable", content=content,
    )
    start = content.index(b"evidence")
    store.put_excerpt(
        "evidence-1", source_id="example", revision=revision,
        start_byte=start, end_byte=start+len(b"evidence"), locator="line 1",
    )
    verified = store.verify_excerpt("evidence-1")
    collections = store.export_evidence([("example", revision)])
```

Source revisions are keyed by logical source ID and SHA-256 of the exact retained UTF-8 bytes. Excerpt IDs are globally unique within this database and bind an exact half-open byte range to a source revision. Changed source bytes produce a new revision; conflicting metadata for the same revision or changed contents of an existing excerpt ID are refused. Repeating an identical insertion is idempotent. Explicit SQLite transactions serialize writes and make a failed insertion recoverable; reads use one snapshot. The module refuses an unrelated or unsupported-version database instead of silently adopting it.

The default export returns metadata and opaque local references rather than excerpt text. Inline text requires both explicit `include_quotable_text=True` and the source revision's `quotable` policy. Restricted and unknown-access revisions remain local references even with the flag. Metadata and locators can themselves be sensitive and must also be reviewed before sharing. An opaque reference is a database-local identifier, not a file path. Use the same database when resolving it.

## Integration with PR #77

The export deliberately uses the source and excerpt fields of the proposed `athena.research-evidence/1` contract in [PR #77](https://github.com/reverez/Athena/pull/77). Select exactly one revision per logical source for each bundle; the store itself can retain multiple revisions. The exported collections can be combined with `schema`, `observations`, `claims`, and `reports` for structural validation. Do not turn a local byte-verification result into a scientific acceptance verdict.

This branch is independently based on main and does not import the benchmark prototype from #77. When both are integrated, move/reuse the validator in the research package as appropriate, and add an end-to-end test that passes exported collections through its real API. Do not build a competing source schema or research scheduler. A trusted caller should bind the source store verification receipt to claims, preserving the distinction between locally matched bytes, original-document provenance and independent semantic review.

## Limits and next steps

- Text-only initial implementation, maximum 8 MiB per source. The digest refers to the exact retained UTF-8 representation, not necessarily the original PDF or web response. Retrieval, original artifact retention and transformation provenance require a separate approved adapter.
- The SQLite database is local plaintext, not a security boundary. The append-only API is not tamper-proof against someone with database write access. Digest checks detect inconsistent local bytes, not coordinated rewriting of metadata and hashes. Use OS-level access controls and an owner-approved retention/deletion policy. No automatic source retrieval, encryption, migration or deletion policy is included.
- The current schema stores one immutable metadata record per source+content revision. Repeated retrieval events or policy changes need an explicit future schema extension; do not overwrite historical records. Access classification is a caller declaration, not legal clearance.
- Continue R01 with integrated evidence validation, provenance metadata, retrieval permissions, independent source checks and human review. E01 receipt integration waits for its ledger integrity/interface review. R02 pilot stays gated.

## Tests

From repository root:

```powershell
python -B -m unittest discover -s benchmarks/research_source_store -p "test_*.py" -v
```

Tests use temporary SQLite files with wholly synthetic contents. No network, model, engine, external dependency, or canonical checkout work. No full R01 acceptance, merge, or live execution is implied.
