# Self-development pilot packs

Reviewed, offline-prepared inputs for attended self-development pilots driven by
`benchmarks/selfdev_pipeline/pilot.py`. Nothing here has run against a model. Each pack directory holds:

- the generated, pinned inputs: `pack.json`, `policy.json`, `registry.json`, `private_reference.json` and
  `pins.json`;
- `build.py`, which regenerates them from Git;
- a held-out `verifier/` that is never part of the exported source;
- `test_pack.py`, the offline controls;
- `RUNBOOK.md`.

| Pack | Lane | Goal | Status |
|---|---|---|---|
| [`d1_schema_index`](d1_schema_index/RUNBOOK.md) | D1 | index the 14 `athena.*` receipt schema identifiers in `docs/runtime-interfaces.md` | prepared; awaiting the owner |
