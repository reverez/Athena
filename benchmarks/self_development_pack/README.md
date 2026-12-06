# Source-only task pack review scaffold

Companion to [supervised self-development methodology](../../docs/strategy/self-development-methodology.md). This offline prototype checks a trusted in-memory source snapshot and a frozen public task manifest against a separately held private evaluator reference. It is not a scheduler, exporter, sandbox, approval or submission adapter.

The owner or Lead selects exact source files and reviews their content for secrets and sensitive material before creating the pack. The manifest includes issue/claim, pinned baseline commit, objective, D1/D2 lane, exact source hashes, one or two existing writable paths, declared public command argument arrays, stop conditions and the proposed 2-attempt/45-minute maximum. Existing public tests may be included read-only; private evaluator bytes and reference must remain outside candidate context. The private reference binds the public manifest SHA-256 to the evaluator digest and reviewer label. The returned summary does not include that reference.

The pure validator rejects missing/extra/altered source bytes, narrow invalid/unsafe path patterns, file/directory and case-fold collisions, hidden/sensitive filename patterns, binary/oversize files and changed manifest/private-reference bindings. It does not inspect a repository, detect arbitrary secret content, authenticate the baseline Git commit, verify actual claim ownership, test commands, evaluator independence or enforce time, scope, network or stop conditions. Public command declarations are data only and must be independently reviewed before use. The source allowlist is intentionally narrow and not a general Windows path or credential scanner. In particular, never export arbitrary local state or rely on path names alone.

Run synthetic controls from repository root:

```powershell
python -B -m unittest discover -s benchmarks/self_development_pack -p "test_*.py" -v
```

No task pack was dispatched, no archive written, no existing runtime changed and no inference or automatic promotion implemented. Lead review, Release A/T0 acceptance and separate owner approval remain mandatory.
