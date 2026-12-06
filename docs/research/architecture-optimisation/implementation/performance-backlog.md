# Inference performance backlog (ranked)

Date: 2026-12-06. Status: offline planning artefact for the inference-optimization workstream (#19, with #18, #20, #21). It is not an accepted ADR, not a configuration change and not permission to run anything. Every plan below is marked `NOT AUTHORIZED TO RUN`; each needs explicit owner approval, the canonical checkout, one attended lease and the resource supervisor. No downloads, cloud fallback, expert pruning, raw NVMe queries or simultaneous engines.

This complements, and does not repeat, the decode-throughput research in PR #51 (`decode-throughput-research.md`: roofline, instrumentation list, upstream sources) and the protocol rules in [experimental-protocols.md](experimental-protocols.md) (EXP-01..13: ABA order, one variable, prompt hashes, quality gate, proven cleanup). New here: a request-level time attribution of the real agent workload, an output-predictability estimate, a correction to the capability audit, a single ranked list and four plan files the existing matrix runner can execute unchanged.

## Evidence classes

Every number below carries one class. Do not promote a number to a stronger class without a new receipt.

| Class | Meaning | Can it justify a configuration change? |
|---|---|---|
| T, theoretical | Arithmetic from sizes, bandwidths or published claims | No |
| S, simulated | Offline replay or proxy over recorded data (cache simulator, n-gram proxy) | No. A simulated cache or speculation gain is never an acceleration claim |
| M, measured throughput | Engine/supervisor receipts from a supervised run (tok/s, slots, hit %, bytes) | Only together with E |
| E, end-to-end verified | Measured run whose task output also passed the independent quality gate (hidden checks / candidate audit), with proven cleanup | Yes, after review; still never auto-promoted |

## 1. Where agent time goes today (class M)

Source: the Strata `server.log` of every agent (Hermes) arm on 3 and 5 December, segmented per engine launch and deduplicated by hash. Each request was split into prefill (up to the first generation-progress line) and decode (to its `done:` line). The four 5 December 22:01–22:19 matrix logs are nested supersets that the launch marker does not separate, so only the largest segment (72 requests) is counted. That is conservative and leaves 9 independent segments.

| Quantity | Value |
|---|---|
| Requests / wall in requests | 140 / 12,142 s |
| Prefill share of request time | 18.8% (2,285 s) |
| Decode share | 81.2% (9,857 s) |
| Mean decode rate (generated ÷ decode s) | 4.82 tok/s |
| Mean generated tokens per request | 339 |
| Decode GPU expert-cache hit (DFlash2) | 16–19% mean per launch |
| Prompt reuse already achieved | 75–80% of prompt tokens per request (prefill checkpoints) |
| Largest agent prompt | 19,700 tokens (p95 about 17K) |

From the 5 December matrix receipt (`experiments/resource-matrix-20261205-220100/matrix.json`, class M):
- expert-file reads were 570–790 MB per generated token;
- about 2.1 GB/s was sustained over a 6-minute arm, against 3.29 GiB/s calibrated QD4 drive throughput;
- with DFlash2 the GPU cache had 300–454 slots and a 16–23% hit rate. `--drafting off` gave 680 slots, a 31% hit rate and 4.54 vs 4.76 tok/s on single-request repair;
- RAM budget 1/4/6 GiB held 608/2,444/3,684 RAM experts and read 792/651/616 MB per token, yet decode ran at 5.75/4.76/4.62 tok/s (one run each).

Interpretation (a hypothesis, not a finding): decode is the dominant cost of agent work. Per-token expert bytes are far above what 3.3 GiB/s allows for 10 tok/s (PR #51 §2 table). The resident budget did not convert fewer file reads into faster decode, which suggests the file reads were partly served from the OS page cache, so the "file" bytes are logical, not physical. Neither the physical share nor the exposed stall time is measured yet. That is why attribution is ranked first.

### Correction to the capability audit

[installed-capability-audit.md](../inference/installed-capability-audit.md) says prefill dominates agent wall time. That holds for the InferSSD Qwen3.6 35B trial: today's attended canary (`experiments/qwen36-canary-20261206-125314`) still showed P2 prefill at 4.48 tok/s. It does **not** hold for the primary Strata Flash-Next path, where prefill is 18.8% and decode 81.2% of request time. Prefill and context reuse work (OPP-02/07, EXP-02) is therefore capped at about a 10–15% wall-time gain on the primary path (class D/T: even halving the remaining unreused prefill only touches that 18.8%). It remains the main lever for the Qwen3.6 intermediate tier (#21).

## 2. What the agent writes (class S)

Source: assistant turns from 7 agent-arm Hermes `state.db` files (shift-roster ×5, parcel-ledger, sensor-refactor; 5 December), read from copies.

- The agent output is 83% tool-call arguments (mostly whole-file writes) and 17% content; no stored reasoning.
- Prompt-lookup predictability: the share of output tokens whose next token is predicted by the most recent earlier matching n-gram in context plus output. Proxy (word/punctuation) tokens give 37.3% (n=3), 29.8% (n=5) and 22.9% (n=8) over 8,628 proxy tokens.
- Limitations:
  - These are proxy tokens, not model tokens, and the score is not draft acceptance.
  - `state.db` keeps only the final session messages (4–5 assistant turns per run), while the engine served 13–72 requests per launch. Retried or abandoned generations are absent.
  - An earlier pass over fewer files gave 43%. The broader figure supersedes it.

Consequence: model-free (suffix/prompt-lookup) speculation is plausible for this workload. The EXP-08 go threshold of 25% is met at n≤5 on the proxy. Strata already keeps internal suffix speculation when `--drafting off` (journal 2026-12-03; audit row "Speculation family"), so the existing `mode: off` arm *is* the model-free speculation arm. It also frees the DFlash2 drafter's VRAM for about 355 more expert slots. Until now it has only been measured on single-request repair, never on the agent task.

## 3. Ranked backlog

Ranking key: expected benefit × evidence strength ÷ (effort × hardware risk), in the directive's priority order (throughput → SSD/expert transfer → prefill/reuse → intermediate models → routing → simulator calibration). "Expected" figures are class T/D ranges, not predictions.

| Rank | ID | Item | Expected benefit | Evidence | Effort | HW risk | Ready plan / next action |
|---|---|---|---|---|---|---|---|
| 1 | PB-1 | Decode-stage attribution with the reviewed `STRATA_DECODE_TIMING` counter pass (EXP-04 extension) | Enabler: tells which of storage wait, transfer, CPU-expert compute or GPU compute bounds decode; gates PB-2..PB-6 | M (decode dominates) | Low (config, 4 arms) | Low (profiling overhead measured by ABBA) | [`plan-20261206-perf-p0-attribution.json`](../../../../benchmarks/resource-matrix/plan-20261206-perf-p0-attribution.json) |
| 2 | PB-2 | Agent task: Strata internal suffix speculation (`--drafting off`, +~355 slots) vs DFlash2 | 0 to +15% agent decode (T): +12 pp hit rate and model-free drafting on 23–37% copyable output; DFlash2 acceptance is 86–95%, so it may also lose | M (repair) + S (proxy) | Low (4 arms) | Low | [`plan-20261206-perf-p0-agent-speculation.json`](../../../../benchmarks/resource-matrix/plan-20261206-perf-p0-agent-speculation.json) |
| 3 | PB-3 | Physical vs logical expert reads: per-arm OS read counters from the supervisor's `system_read_gib` against engine `file_gb_read`, from PB-1/PB-2 receipts | Decides whether SSD-read reduction or page-cache/RAM-tier work matters | M once PB-1 runs | Very low (analysis only) | None | Analysis of PB-1/PB-2 receipts; no extra run |
| 4 | PB-4 | Agent context right-sizing, 32K vs 64K (largest prompt 19.7K) | Small and uncertain: repair slots were 305 at 32K vs 325 at 64K (non-monotonic, probably launch-time free VRAM). Only worth it if more slots appear | M (n=1 per context) | Low (4 arms) | Low; stop on truncation | [`plan-20261206-perf-p1-agent-context.json`](../../../../benchmarks/resource-matrix/plan-20261206-perf-p1-agent-context.json) |
| 5 | PB-5 | Resident RAM tier × OS page cache: 2 vs 6 GiB, three repeats each | Settles whether a larger resident budget helps or hurts decode; current single runs conflict with 3 December multi-turn runs | M (n=1, conflicting) | Low (6 arms) | Low; 6 GiB skipped unless admission selects it | [`plan-20261206-perf-p1-budget-repeats.json`](../../../../benchmarks/resource-matrix/plan-20261206-perf-p1-budget-repeats.json) |
| 6 | PB-6 | Offline expert-cache policy replay (#20, PR #32/#57 simulator) calibrated on PB-1 traces | Upper bound only (S). Read-volume gain must be re-measured live before any claim | S | Medium | None offline | Needs route traces. `STRATA_ROUTE_STATS`/`ROUTE_DUMP`/`TRACE_ADAPT` are undocumented research switches with unknown output size; read source and bound output before proposing a capture arm. Owner: #20 |
| 7 | PB-7 | Bounded conversation cache (EXP-02/OPP-02) | ≤10–15% wall on Strata (prefill 18.8%, reuse already 75–80%); larger for Qwen3.6 | M (attribution) | Medium | Medium (RAM competes with expert tier) | Defer until PB-5 settles RAM allocation |
| 8 | PB-8 | Intermediate tier: Qwen3.6 35B prefill/CPU-worker stability (#21) and gpt-oss-20b in memory (#18) | Large for easy/medium steps if quality holds: decode-bound 4.8 tok/s primary vs an in-memory MoE | C/B (PR #35 compatibility check); Qwen3.6 canary negative | Medium–high | Medium; gpt-oss needs a 12.1 GB download approval and an ADR | Qwen3.6: reuse the existing canary protocol. gpt-oss: blocked on owner decision (PR #35) |
| 9 | PB-9 | Difficulty-based routing of easy steps to Gemma E4B (57–62 tok/s) | Large wall-time reduction per routed step; never counted as primary tok/s | M (speed only) | Medium | Low; quality risk | Needs held-out multi-file tasks and an independent gate before any routing |
| 10 | PB-10 | Strata quick tuner (EXP-01/OPP-01) | Unknown; may change several knobs at once | B | Low | Medium (multi-variable) | After PB-1..PB-5 baseline exists |

Not in the backlog: `STRATA_KV_GROW` (rejected: it needs the whole expert arena in RAM), `STRATA_ADAPT_OVERLAP` (same prerequisite; upstream reports a regression on RTX 5070 Laptop), and `STRATA_RAM_ADAPT=8` (measured 0.838× prefill). The plan checker refuses these, the route-dump/trace switches and any override of the RAM budget or conversation cache.

## 4. Protocol for the four plans

All four plans run through the existing harness, unchanged:

```
python -B scripts/Run-ResourceMatrix.py --plan benchmarks/resource-matrix/<plan>.json
```

The runner waits for a free lease and no engine, refuses on a recovery barrier, applies RAM admission (it skips arms, never forces them), runs one arm at a time through `Invoke-StrataThroughput.py` under the supervisor, and stops the matrix when an arm's cleanup or lease release is unverified. `python -B scripts/Test-PerformancePlans.py` checks the plans offline:
- runner and launcher argument rules;
- exactly one variable and two conditions per group;
- balanced ABBA (or ABBAAB) order;
- excluded switches;
- the authorization notice;
- a drift check against the launcher's own patterns.

Fixed controls in every arm:
- Flash-Next IQ3_XXS pack and engine 0.1.72 / control 0.2.24;
- KV `q4_0` (above 4K), `--parallel 1`, `--tune skip`, `conversation-cache-mib=0`;
- the same suite and prompts, 45 s settle between arms, 1,800 s supervisor cap.

Record for each arm:
- the resolved launch line;
- decode/prefill tok/s, generated tokens, GPU slots, RAM experts, hit %, file MB per token;
- supervisor `system_read_gib`, minimum available RAM, warnings and cleanup;
- for agent arms, the hidden/public check result and candidate hash.

Before trusting PB-1 numbers, confirm in the launch log that the `--engine-set` override appears after `conversation-cache-mib=0`. It is unverified whether a later duplicate `--set` wins.

Quality gate:
- Agent arms count only if the task's independent hidden checks are recorded.
- A faster arm with fewer hidden passes is a regression, not a win.
- Speculation can never change committed tokens (target verification), but a different wall time can change agent behaviour, so the result is compared, not assumed.

Stop rules:
- Stop on any supervisor abort or warning, unverified cleanup, lease not released, a recovery barrier, or minimum available RAM below the policy floor.
- For PB-4, stop on any context-limit or truncation message.
- Do not continue with a different setting after a failure; report it.

Analysis:
- Compare medians per condition, with the spread.
- Report both orders (A-first, B-first) to expose warm-up drift.
- A difference smaller than the spread between identical arms is "no effect".
- Classify every result M or E (section above). Do not extrapolate from repair to agent or from n=2 to a default.
- PB-3 uses the same receipts: physical share ≈ supervisor system read ÷ engine file read (an upper bound, since background reads are included).

Decision use:
- A positive E result becomes a proposal on the issue for owner review, never a default change.
- Negative results are recorded with the same detail.

## 5. Status and next steps

- Plans and checker are offline and reviewed only by this workstream. Nothing has run. The runner itself is unchanged.
- Order of execution, if the owner authorizes: PB-1 → PB-2 → (PB-3 analysis) → PB-5 → PB-4. That is about 4 × 30 min, 4 × 30 min and 6 × 20 min of attended supervised time.
- Wiring `Test-PerformancePlans.py` into CI touches the shared `ci.yml`, so it is proposed for the Lead Engineer rather than done here.
