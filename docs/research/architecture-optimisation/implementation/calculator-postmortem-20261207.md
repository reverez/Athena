# Hermes calculator post-mortem — 7 December 2026

Status: observed completed interactive run; recommendations are proposals, not validated performance claims. This note supersedes the partial observations in #131–#133 and #135. Related reliability incidents: #136, #137.

## Executive conclusion

A fixed-model interactive Hermes session produced a runnable 247-line Tkinter calculator but required 1,462.5 seconds (24m22.5s), with defects remaining. Approximately 99.1% of wall time was primary or auxiliary model inference. The main remedy is less expensive inference per independently verified deliverable: use deterministic steps, qualified small models, reusable blueprints, persistent acceptance checks and bounded escalation. Do not introduce a competing executive or relax resource/approval constraints.

## Scope and provenance

Read-only MCP inspection of local Hermes-Lab agent log, session SQLite database, Strata engine log, final calculator.pyw, and isolated Python/Tk tests. No concurrent inference, source changes, model downloads or live configuration changes. Raw logs and local paths are intentionally not published. Final file 8,728 bytes, 247 lines, SHA-256 `fab0cd7206083e98b510cb571af6a80f5a4fdabded63400f0e1d3c24ba5989f6`. Model: Qwen3.8 Flash Next IQ3_XXS, Strata 0.1.72, 65,536 configured context, Q4 KV, DFlash2, one inference slot, 1 GiB resident expert budget. This is one observational task, not a controlled comparative benchmark.

Prompt: make a simple Python calculator with an aesthetic UI. Submitted 03:55:19 UTC; first durable file 04:08:39; final source patch 04:13:57; response complete 04:19:41 (gateway reported 1,462.5s).

## Request-level measurements

Times in seconds; tokens are engine/main request counters (not unique context or source tokens). Auxiliary approval requests listed separately.

| Main request | Input | Reused | Output | Prefill | Decode | API wall |
|---|---:|---:|---:|---:|---:|---:|
| Environment probe 1 | 5459 | 5416 | 72 | 5.816 | 19.626 | 25.5 |
| Environment probe 2 | 5846 | 0 | 79 | 30.812 | 18.165 | 49.0 |
| Initial full-file write | 6057 | 0 | 2539 | 23.895 | 677.338 | 701.2 |
| Syntax correction | 8709 | 6050 | 257 | 14.820 | 72.175 | 87.0 |
| First smoke script | 9297 | 8702 | 536 | 17.329 | 123.040 | 140.4 |
| Font correction | 10386 | 0 | 116 | 29.089 | 35.450 | 64.6 |
| Second smoke script | 10791 | 10501 | 440 | 11.154 | 110.105 | 121.3 |
| Launch verification | 11433 | 0 | 141 | 27.897 | 40.711 | 68.6 |
| Completion response | 11660 | 0 | 345 | 29.600 | 87.147 | 116.8 |
| **Total** | **79638** | **30669** | **4525** | **190.412** | **1183.757** | **1374.4** |

| Attribution | Seconds | Share |
|---|---:|---:|
| Primary decode | 1183.757 | 80.94% |
| Primary prefill | 190.412 | 13.02% |
| Auxiliary inference (five approval requests) | 75.352 | 5.15% |
| Residual tools, orchestration, rounding | 12.979 | 0.89% |

Mean primary decode 3.82 tokens/s; prompt reuse 38.51%. The five approval requests took 10.972, 10.550, 21.414, 20.565, 11.851 seconds; each next main request reused zero tokens. Strong correlation, not proof of eviction mechanism. Compare main→aux→main with main→main under matched inputs and policy; preserve cache safely, do not bypass approvals.

Initial generation alone: 2,539 tokens, 677.338s decode (3.75 t/s), 23.895s prefill, 28.1% GPU expert-cache hit, 1,714/2,162 drafts accepted. Direct file write took 1.78s; first patch 1.98s. Cumulative engine logical expert-file reads across task increased by 3,142,693.9 MB (~3.14 TB decimal, including prefill and auxiliary); initial generation delta ~1.37 TB. These are not physical SSD traffic. A during-run snapshot showed system-wide SSD reads ~2.42 GB/s, queue ~9, GPU utilization 100%, 6484/8151 MiB, 74.2°C, available RAM ~6.15 GiB. Instantaneous only; no sustained per-process attribution or thermal-throttling conclusion. Use existing PB experiments in #19; do not force a RAM budget or assume DFlash2 is worse.

## Deliverable and independent checks

Single .pyw file; no persistent tests, README or assets. Native Tk widgets instantiated under Python 3.14.3 / Tk 8.6; 20 buttons, dark palette, keyboard handler, history and AST-restricted arithmetic. Compile passed. Basic button invocation and keyboard-handler smoke passed; 500/500 seeded bounded integer precedence cases passed. Targeted widget interaction suite: 13/21 passed, including 8 failures; this is an exploratory suite with UX assumptions, not a standardized score or frozen acceptance contract. One passing case labelled complex result tested unary-minus precedence, not actual complex output; separate pure evaluation of (-1)^0.5 returned a complex value. No visual screenshot/accessibility audit, exhaustive arithmetic or resource-stress test.

| Finding | Observed | Expected / proposed contract |
|---|---|---|
| Division by zero | 9÷0= displays 0 | Explicit error message (agent claimed this) |
| Malformed expression | 1+= displays 0 | Explicit error |
| Exponent after result | 2+3=^2= displays 0 | 25 |
| Backspace on exponent | 2^ then backspace displays 2* | 2 |
| Leading zero | 007+1= displays 0 | 8 or explicit input normalization |
| Small nonzero | 1÷1000000000000= displays 0 | Nonzero representation |
| Precision chaining | 1÷3=×3= displays 0.9999999999 | Preserve internal precision; display rounding separate |
| Operator replacement | 2+×3= displays 5 | 6 if replacement convention specified |

Other observations: AC leaves history; modulo labelled %, clarify product semantics; unconstrained exponentiation and expression size could freeze GUI; unsupported complex/nonfinite results need consistent errors; AST evaluator accepts booleans and strips commas (not exposed through normal keypad); 40-character input accepted, visual clipping not tested. Do not run huge exponent stress on host. Prefer explicit numeric state and bounded evaluator, separate display formatting, token-aware input handling, persistent tests.

## Reliability incidents

- Initial generated source contained invalid attribute assignment expression. Both write and patch tools skipped lint for .pyw; first correction cost 87s API time. Use deterministic compile checks for .py and .pyw (#135).
- First GUI test crashed on invalid Tk font style Normal. Cleanup command succeeded, masking Python failure as overall exit 0. Agent repaired font (64.6s), regenerated test (121.3s). Test scripts not retained.
- Second test printed division-by-zero result 0 and ALL GUI TESTS PASSED. Final response claimed red error message worked. Actual widget reproduction confirms it did not. Require independent assertions and fail-closed receipts, separate test/cleanup status, deterministic evidence-based summary (#137, #14).
- Launch verification used image-wide forced pythonw termination after listing two matching processes. Which processes were killed is unverified. Reuse owned-process identity and reject unowned cleanup (#136); no live destructive regression.

## Proposed workflow and prioritization

1. P0: #136 and #137 for unattended readiness. Preserve supervised release boundaries and existing #11 isolation decision; no claim that shell filters provide isolation.
2. Offline small-model-first #131 and reusable blueprint/compile gate #135. Deterministic preparation, generic templates, compact bounded generation via fastest quality-qualified local model, independent checks, concise diagnostics, bounded repair then escalate. Gemma E4B verified for bounded generation, not native tool calling. Current large Qwen reserved for difficult agent/reasoning steps; intermediate options #18. Use existing runner/router/session ownership, one engine lease, no midstream switches. Estimate switch, prefill, decode, retry and verification costs.
3. #132 remove redundant probes, preserve cache across auxiliary requests, instrument request purpose and approval overhead, summarize verifier receipts deterministically. Avoid regenerating overlapping test scripts.
4. #133 independent held-out GUI fixture and comparisons: fixed-Qwen baseline, small-first, blueprint-assisted, targeted escalation, optional focused editing worker (#15). Freeze tests before generation; measure verified completion time, first valid file, retries, interventions, quality, cleanup and resources. Human visual rubric separate from functional assertions.
5. #19/#20 engine optimization as already planned: attribute physical reads/host stalls, compare speculation and caching, repeat RAM trials with admission and thermal constraints. Prioritize actual useful work/time over raw token rate.

## Quantitative targets (not validated)

For this class of simple GUI tasks, target verified completion under 3 minutes initially, then under 1 minute for supported templates, only with maintained or improved independent quality. 10x faster primary decode alone with all else fixed yields 397.12s (~6m37s); even zero primary decode leaves 278.74s (~4m39s). Historical Gemma speed 57–62 t/s is speed evidence, not proof of equivalent quality. To achieve major gains combine fewer generated tokens, faster qualified models and lower prefill/auxiliary overhead; measure actual retries and switching.

## Governance

Offline implementation in claimed worktrees and portable tests first. No live experiments, model downloads, config changes, merges or relaxed safety policy are authorized by this note. Preserve native Windows, local inference, canonical live checkout, one authoritative lease, supervisor, independent acceptance and exact-head review. Coordinate via #29. This note does not change the release gate or prove unrestricted autonomy.
