# I05 offline context fixture foundation

Refs [#21](https://github.com/reverez/Athena/issues/21) and [#81](https://github.com/reverez/Athena/pull/81). Synthetic, standard-library only; no engine, model, API or runtime changes.

Run the offline tests from repository root:

```powershell
python -B -m unittest discover -s benchmarks/context_foundation -p "test_*.py" -v
```

The fixture generator returns a public prompt, a manifest and a **private** expected-answer dictionary. The verifier owner must generate and retain held-out seeds and private expected results outside the candidate workspace. Pass only the public prompt to the model. Do not pass the Fixture object, expected answer, seeds, scorer implementation or per-field feedback to the candidate. The example tests are development controls, not held-out tasks. This is a separation convention, not OS isolation. Hash the actual serialized request and scorer revision independently before a run; the generator hash is only a text-prompt hash.

Seven cases cover early/middle/late retrieval, cross-record arithmetic, stale version distractor, absent evidence and a bounded prior-state transition. The latter is a one-request representation of continuation, not actual multi-turn endurance. Case-level and field-level verdicts are separate. Strict JSON rejects extra/missing fields, duplicate keys and incorrect types. The scorer does not execute model output. No network or file writes.

## Integration handoff

1. Review and freeze generator/scorer revision, case mix and private seeds. Fixture size is adjustable by record count, not by a token estimate.
2. The evaluation owner supplies the actual pinned tokenizer and chat serialization for the approved route. Generate with bounded record counts, measure complete serialized input, adjust record count or controlled padding before freeze, and independently measure fact offsets in actual token bands. Character offsets are only anchors. Do not assume token counts are monotonic or prefix tokenization always composes exactly. If an exact band/target cannot be achieved, record it as not feasible.
3. Freeze actual serialized input hash, token-count semantics, expected evidence, reserve and tolerance. Use existing supervised runtime and receipt contract; never launch here. Supply backend-observed input and truncation evidence to assess_occupancy. It classifies declared values, not proof of backend measurement or admission.
4. Independently score raw response, attach sanitized result, exact response digest and measurement sources. Do not mark context pass unless all predeclared correctness, occupancy, safety and cleanup gates pass. Field failures are not averaged into success. Run held-out checks without revealing feedback.
5. Existing Phase 0, route approval and attended progression remain required; actual tokenizer integration, exact token bands, real multi-turn continuation, resource receipts, and endurance remain open.

The default ±1% declared tolerance is a proposal from #81, not an approved study threshold. No real model results or milestone acceptance.
