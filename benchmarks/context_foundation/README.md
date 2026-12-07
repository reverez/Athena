# Context foundation (#21)

An isolated offline scaffold accompanying the [preregistration protocol](../../docs/research/architecture-optimisation/implementation/actual-context-endurance-protocol.md). It creates deterministic synthetic inventory prompts with three dispersed records, a conflicting revision, missing evidence, cross-record arithmetic and a next-turn control. It scores structured output independently and refuses inconsistent declared occupancy evidence. Standard library only; no engine, subprocess, filesystem writes, network, model download or runtime import.

Run the public synthetic controls with Python 3.12:

```powershell
python -B -m unittest discover -s benchmarks/context_foundation -p "test_*.py" -v
```

## Adapter handoff

- Import `generate(seed, rows)` from the fixture module in an isolated evaluator context. The returned object includes private expected answers: pass ONLY its prompt to the worker. Freeze private held-out seeds outside the candidate workspace; the checked-in tests and seeds are not held-out acceptance evidence.
- Adjust rows using the pinned real tokenizer and full chat serialization until planned input is within the preregistered tolerance. Row count and approximate document positions are not token measurements. Freeze actual serialized input hash, tokenizer and template hashes, marker token offsets and count semantics. The marker offset is the highest-revision record start (not a repeated ID in the question). If actual token offsets or backend counts are unavailable, retain unverified status. The scaffold does not perform tokenization, sizing search or instrumentation itself.
- Send the exact pinned input through the approved native runtime only after its gates. Obtain the real backend count/truncation evidence, verify exact request identity independently, then call `occupancy(frozen, receipt)`. The receipt fields are declared trusted inputs, not proof that a model ran. Current proposed policy requires equal planned/backend counts using the same semantics, within 1% of target, with output reserve; deviations require explicit review, not silent normalization.
- Score the response with `score(response, fixture.expected)`. Per-case verdicts are independent; the top-level JSON must have exactly the requested keys. The middle case combines retrieval with revision selection. All three retrieval questions and arithmetic share one prompt; this is a small multi-case screen, not a broad reasoning benchmark.
- After an independently accepted first turn, `continuation(fixture)` provides a second-turn prompt and private expected result. The actual client must retain the first-turn history; this helper does not verify state retention.
- Persist real attempt receipts and independent verdicts using the preregistration protocol and existing runtime/evidence ownership. The helpers never authorize progression, release, or acceptance. The next implementation work is native tokenizer/serialization instrumentation, held-out fixture freezing, resource receipts, admission/recovery stubs and attended validation.

## Limits

Synthetic tests use declared counts and hashes, not real model output or real tokenizer data. Hashes are identifiers, not authenticated measurements. This code is not a filesystem/security boundary or a benchmark runner. No context capacity, throughput, endurance or #21 acceptance is demonstrated.
