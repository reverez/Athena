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

## Offline calibration helper

`calibration.calibrate` accepts evaluator-owned pure `serialize(prompt)` and `count_tokens(serialized_text)` callbacks and a target. It searches a bounded set of record counts (default 12 trials, maximum 32), returns the closest measured planned count, serialized input SHA-256 and attempted counts. The adapters must be pinned offline code: no network, backend requests, or engine start. The serialized text must be the exact UTF-8 input representation whose token count is being reported. The heuristic does not guarantee a target is reachable or assume token counts are monotonic. A successful calibration is **planned**, not backend-observed occupancy. Actual token position validation remains a separate independent step; no prefix-count assumption is used. Tests use fake counters only and do not establish real token accuracy.

## Consolidated #81 evidence and next-turn controls

This branch preserves the [full preregistration protocol](../../docs/research/architecture-optimisation/implementation/actual-context-endurance-protocol.md) from #81 and adds `evidence.verify_occupancy(fixture, frozen, receipt)` as the stronger declared-evidence check. Keep the original `assess_occupancy` as a numeric classifier only. Freeze task ID, prompt/serialization/tokenizer/template/route-config/evaluator hashes, full-input count semantics, planned tokens, target, effective limit, reserve, tolerance and actual token marker offsets. Obtain matching declared receipt fields independently, including backend-observed count, effective limit and reserve, actual marker offsets, admission and nontruncation. The proposed tolerance is 10000 ppm (1%); `tolerance_ppm` must be explicitly frozen, never implicitly supplied by this gate. Measure each marker at the zero-based index of the first token intersecting the corresponding fixture manifest's anchored row in the full serialized input. Missing, invalid or unordered anchors fail the gate; markerless second turns are scored separately, not treated as occupancy evidence. Exact planned/backend count agreement under the same semantics is required. A passing consistency gate is not authenticated instrumentation, independent execution evidence or study acceptance. Real resource and cleanup evidence remains mandatory.

`evidence.prepare_next_turn(first_fixture, first_response)` requires a correct compose response using the existing independent scorer, then binds the exact prior response and prompt hashes to a second-turn fixture. It does not reveal the prior key or sum in the follow-up prompt. Use the existing `score` API on the second response. The actual client must retain and independently verify the full history; a passed synthetic next-turn score does not establish real history retention. Keep both the original one-request prior-state control and this distinct next-turn helper.

The nine synthetic evidence tests complement the original fifteen fixture/calibration tests. Keep #81 and #83 from merging independently; this consolidation includes #81's protocol and stronger checks without importing its conflicting fixture API or second CI workflow. The Lead reviews the exact combined head and decides supersession and integration; no native adapter or live slot is authorized here.
