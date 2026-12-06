# PB-11: offline cost-aware speculative window foundation

Refs #19, #20, #51, #60 §6. This pure Python module is an analytical **method prototype**, not a route trace importer, a cache policy, or a Strata feature. No model weights, runtime, launch flags, or host resources are touched.

## Rationale

The preliminary PB-2 shift-roster runs in #60 reported DFlash2 4.62/4.65 tok/s and suffix-only 4.16 tok/s, with file MB per token 586/604 versus 610 despite the larger reported GPU cache under suffix-only. One suffix arm did not launch. The result is unbalanced, not proof of a universal DFlash2 advantage. PB-1 host jobs are not proven I/O wait; stage-wide read accounting is not decode-only. A plausible lever is sharing expert demand inside a verification window while avoiding unnecessarily expensive rejected proposals.

For hypothetical windows of width k, count routed expert occurrences and distinct layer-expert identities within each window. For layer l with per-expert bytes b_l and routed sets E_l,i, compute:

- unshared bytes = sum over l,i of b_l * |E_l,i|
- window union bytes = sum over l of b_l * |union over i of E_l,i|
- aggregate reuse = 1 - total union bytes / total unshared bytes

Mixed sizes are supported. IDs from different layers are never pooled. Windows stop at request boundaries; partial tails retain actual length. Width one must have zero within-window reuse. This accounting assumes each unique expert's complete payload is demanded once per window and ignores actual engine tiling and storage layout; union bytes are neither physical reads nor a lower bound on all actual I/O.

The optional what-if calculation explicitly takes emitted tokens per window (including at most one bonus), fixed non-read cost, per-position non-read cost, assumed resident fraction and hypothetical read bandwidth for each actual window length. It adds read and non-read time serially, with no assumed overlap. Aggregate throughput is total expected emitted tokens divided by total assumed wall time, not the mean of per-window speeds. The resident fraction is a scalar sensitivity input, not a cache simulation. Double counting read time in the non-read cost makes the scenario invalid. There is no default calibration or automatic window recommendation.

## Reproduce synthetic tests

```powershell
python -B -m unittest discover -s benchmarks/window_cost_foundation -p "test_*.py" -v
```

Tiny hand-checkable synthetic example: four positions across two requests, two layers (100 and 200 bytes per expert). Width 1 gives 1600 union bytes; width 2 gives 1300, a 18.75% reduction versus independent token demand. This is arithmetic for the fixture, not an Athena measurement.

## Integration handoff

1. Reuse the accepted `scripts/expert_cache_sim.py` parser and policy engine rather than adding a second cache simulator. Map verified **proposal** positions and request boundaries into this representation only after route-capture semantics are known. A trace containing a pre-unioned verify row cannot reconstruct per-position sets; never invent them or split it into fake token rows.
2. Real verification traces must carry window boundaries, accepted/emitted token counts (and bonus semantics), per-layer geometry and mixed byte sizes, trace/profile pins, phase, engine/config pins and same-interval timing. A committed-token trace alone misses rejected proposals. Changing window size also changes future proposal trajectories; re-windowing a fixed hypothetical sequence is a sensitivity analysis, not counterfactual inference.
3. Before claiming any predicted improvement, satisfy #20 calibration and independent provenance checks, obtain separate decode-only per-process reads and attributable timing, and account for cache placement, prefetch, parallelism, rejection, verifier bonus, and possible CPU/GPU overlap. Use matched workload/seed pairs and report per-request variability, quality and acceptance gates. Missing or skipped arms are never imputed.
4. Only after review, propose a bounded live A/B for one parameter with the existing matrix runner and one approved attended lease. Preserve admission, cleanup and warning stop rules. DFlash2 remains default; no launch, download or engine change is authorized here.

The Inference Optimization owner retains actual trace capture, cache replay, calibration, implementation of a window-sizing policy and any future engine ADR. Independent review and owner authorization are separate from synthetic test success.

## Existing simulator synthetic-format integration

Run from the repository root:

```powershell
python -B -m benchmarks.window_cost_foundation.synthetic_trace
python -B -m unittest discover -s benchmarks/window_cost_foundation -p "test_*.py" -v
```

The example reuses the actual `scripts.expert_cache_sim` synthetic generator, serialization and parser to compare widths 1, 2, 4 and 8 on two fixed tiny synthetic request traces. The adapter accepts an explicit tuple of byte snapshots, one request per snapshot, and records their SHA-256 digests. Bounds: 8 MiB per trace, 32 MiB aggregate, 32 requests and widths 1–64. It requires the same geometry, full top-k rows, all layers and contiguous decode positions starting at zero; rejects prefill, verify unions, non-synthetic labels, incomplete rows and ambiguous request boundaries. It never reads a live trace or treats committed decode routes as actual speculative proposal trajectories. Byte pins identify inputs, not independent provenance. No cost recommendation or calibration is produced. The eight extra tests exercise the actual format and verify nesting/boundary properties; arbitrary non-nested widths need not be monotonic. #95 byte-binding and #20 live measurement remain separate and should be retested on the eventual combined tree.

## Proposed EXP-04 capture-packet review (separate from PB-11)

`calibration_packet.review_packet(plan_raw, plan_pin, receipt_raw, receipt_pin, trace_raw, profile_raw=None)` checks a proposed additive extension of the simulator's existing live-receipt fields. The external plan pin must be retained before measurement, and the receipt pin independently retained after capture. It matches declared run/model/engine/config/capture-tool identities, policy and budget, exact trace and profile bytes, undrafted complete decode, absolute warmup token-index cutoff and measured start/end/count. The hit-rate denominator must equal the count of routed expert accesses on the selected complete top-k rows; elapsed milliseconds divided by selected token count must reproduce the declared metric. A static policy requires a separately routed, matching profile. The plan also binds replay pin fraction, decay half-life, drive rate and non-read compute assumptions. These are proposed semantics, not verified Strata counter semantics: the Inference owner must confirm actual counters and units, capture tooling, independent provenance and policy equivalence before integrating. The 8 MiB trace snapshot limit is for this bounded review scaffold, not the eventual live streaming adapter; #95 retains the streaming parsed-byte implementation. Receipt SHA-256 and matching metadata do not authenticate execution or prove that a trace labeled measured is genuine. Tests deliberately fabricate measurement-shaped inputs and never produce calibration approval. Every successful packet returns `calibrated:false` and `use_for_decisions:false`; independent replay and numerical gate validation remain separate. No actual live receipt, capture tooling, engine invocation or simulator policy change is included.
