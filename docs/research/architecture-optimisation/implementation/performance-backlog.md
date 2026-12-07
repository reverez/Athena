# Inference performance backlog (ranked)

> **Implementation order (7 December 2026):** Follow the [foundation-first execution order](../../../strategy/foundation-first-execution-order.md) and [master tracker #29](https://github.com/reverez/Athena/issues/29). The original milestone, phase and package IDs below are retained for traceability; their numerical sequence is not a dispatch queue. Existing evidence, acceptance criteria and safety/owner gates remain unchanged.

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

**Update 2026-12-06 (PB-1/PB-3, §6; preliminary):**
- Per-request engine file reads and system-wide OS disk reads in the same request stage agree within 0.2–0.3 GiB. That is consistent with mostly physical reads, but it does not prove every expert read was physical or exclude page-cache hits, so the page-cache question remains open.
- Decode window time is about 95% host-side per-layer work. What that work consists of, and how much of it is I/O wait, is unmeasured.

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
| 3 | PB-3 | Physical vs logical expert reads: per-arm OS read counters from the supervisor's `system_read_gib` against engine `file_gb_read`, from PB-1/PB-2 receipts | Decides whether SSD-read reduction or page-cache/RAM-tier work matters | M, partial 2026-12-06: consistent with physical, not proven (§6) | Very low (analysis only) | None | Needs per-process / per-phase read attribution (e.g. engine-process I/O counters over decode only) |
| 4 | PB-4 | Agent context right-sizing, 32K vs 64K (largest prompt 19.7K) | Small and uncertain: repair slots were 305 at 32K vs 325 at 64K (non-monotonic, probably launch-time free VRAM). Only worth it if more slots appear | M (n=1 per context) | Low (4 arms) | Low; stop on truncation | [`plan-20261206-perf-p1-agent-context.json`](../../../../benchmarks/resource-matrix/plan-20261206-perf-p1-agent-context.json) |
| 5 | PB-5 | Resident RAM tier × OS page cache: 2 vs 6 GiB, three repeats each | Settles whether a larger resident budget helps or hurts decode; current single runs conflict with 3 December multi-turn runs | M (n=1, conflicting) | Low (6 arms) | Low; 6 GiB skipped unless admission selects it | [`plan-20261206-perf-p1-budget-repeats.json`](../../../../benchmarks/resource-matrix/plan-20261206-perf-p1-budget-repeats.json) |
| 6 | PB-6 | Offline expert-cache policy replay (#20, PR #32/#57 simulator); PB-1 gives aggregate targets only, not trace-backed calibration | Upper bound only (S). Read-volume gain must be re-measured live before any claim | S | Medium | None offline | Needs route traces. `STRATA_ROUTE_STATS`/`ROUTE_DUMP`/`TRACE_ADAPT` are undocumented research switches with unknown output size; read source and bound output before proposing a capture arm. Owner: #20 |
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
- PB-3 uses the same receipts. Compare the engine's per-request file reads with the supervisor's system-wide reads over the same stage, in the same unit (GiB). System-wide counters include every process and every phase, so agreement is consistency, not proof.

Decision use:
- A positive E result becomes a proposal on the issue for owner review, never a default change.
- Negative results are recorded with the same detail.

## 5. Status and next steps

- Plans and checker were written offline. PB-1 and PB-2 ran on 2026-12-06 with owner authorization (§6). Both are accepted as **preliminary** measurement evidence.
- Per owner directive (2026-12-06): no further live optimization experiment, retry or arm. PB-4, PB-5 and the skipped S3 stay unrun. PB-6 and PB-11 are offline planning only. Release A integration and interactive validation take priority. The runner itself is unchanged.
- Wiring `Test-PerformancePlans.py` into CI touches the shared `ci.yml`, so it is proposed for the Lead Engineer rather than done here.

## 6. Results, 2026-12-06 (PB-1, PB-2, partial PB-3) — preliminary

The owner authorized PB-1 then PB-2. Both ran from the canonical checkout (`main` at `3419def`), with plans read from this branch and one supervised lease per arm. Before the runs, the owner closed Spotify and Chrome so that admission would grant 4 GiB; ChatGPT stayed open. Settings were the fixed controls of §4: 64K context, q4_0 KV, a 4 GiB resident budget and `conversation-cache-mib=0`. Engine 0.1.72 / control 0.2.24, interpreter `runtimes/strata-0.2.24/control/python/python.exe` (3.12.15). The Lead Engineer's review accepted these results as preliminary measurement evidence, and DFlash2 stays the default.

### Matrix summary (every planned arm accounted for)

| Matrix | Arm | Outcome | rc | Supervisor abort / warnings | Cleanup | Lease released |
|---|---|---|---|---|---|---|
| `resource-matrix-20261206-131257` (PB-1, first attempt) | H1-base | failed launch | 3 | none / [] | true | true |
| | H2–H4 | never launched: the runner stops after a failed arm | — | — | — | — |
| `resource-matrix-20261206-131438` (PB-1) | H1-base, H2-timing, H3-timing, H4-base | completed | 0 | none / [] each | true each | true each |
| `resource-matrix-20261206-132532` (PB-2) | S1-dflash2, S2-suffix, S4-dflash2 | completed | 0 | none / [] each | true each | true each |
| | S3-suffix | skipped by admission: 13.49 GiB available, granted 1 GiB < 4 GiB; never launched | — | — | — | — |

The failed launch was operator error: the system Python 3.14 lacks `regex`, so the engine exited while loading (`ModuleNotFoundError`, about 8 s). The documented interpreter is in [operations.md](../../../operations.md).

S3 was not retried (13.3 GiB available afterwards, and the directive now forbids it). It is **not imputed**, so PB-2 is unbalanced: one suffix arm against two DFlash2 arms.

Committed `arm.json` files are configuration only. The cleanup and lease outcomes above come from the local `supervisor.json` and `matrix.json`. After the runs, no matrix process, engine, lease holder, barrier or listener on 18000–18200 remained (handoff on #29).

### PB-1: decode timing, repair suite

| Arm | Decode tok/s | Accept % | GPU hit % | Slots | Prompt / decode s | Min avail RAM |
|---|---|---|---|---|---|---|
| H1 base | 5.96 | 93.6 | 21.5 | 414 | 10.1 / 36.2 | 7.10 GiB |
| H2 timing | 5.08 | 93.6 | 21.6 | 414 | 10.6 / 42.6 | 6.83 GiB |
| H3 timing | 5.22 | 94.2 | 21.6 | 414 | 10.3 / 41.4 | 6.88 GiB |
| H4 base | 5.09 | 92.6 | 21.5 | 414 | 10.0 / 42.6 | 7.11 GiB |

The prompt was 446 tokens and every arm generated 217 tokens.

**Instrumentation overhead: inconclusive.** Means are 5.15 tok/s with timing and 5.525 without (n=2 each). The two baseline arms alone differ by 0.87 tok/s. These data can't tell whether the timing pass costs about 7% or nothing; it is not shown to be negligible.

**Candidate quality:**
- *Operator review (not executable acceptance):* I read the four candidates against the fixture's public tests (overlap, separate, empty) and judged them correct. H1–H3 are byte-identical (`a681a755…`); H4 (`2d220e06…`) differs only in one local variable name.
- *Executable acceptance:* the repair suite records `candidate_state: syntax-valid; awaiting independent review`. No executable hidden acceptance ran for these candidates.
- The H4 difference shows decoding is not bit-reproducible across launches.

**Decode attribution (M).** Timing log excerpts from the arm's own lines in `strata-matrix-20261206-131438-arm-2/engine.log` (H3 is equivalent at 752.51 ms/window):

```
strata decode timing: 55 windows, avg T 4.15, 3.95 tokens/window, 774.09 ms/window = adapt wait 0.34
  + verify 754.45 (GPU-reach wait 18.73 + per-layer host 733.91 [plan 0.29 actq 0.48 jobs 584.41 CPU 148.31]
  + stage 0.03) + commit/emit 0.14 + draft 2.83 + adapt join 16.31 + other 0.01;
  per layer-window: CPU experts 21.82 (30.83 entries), VRAM hits 8.56, PCIe 1.72; 18.9 swaps/window
```

The other timing line in each arm is the 1-token warm-up and is excluded.

| Bucket | ms per window | Share |
|---|---|---|
| Window total (55 windows, 3.95 committed tokens each) | 752–774 | 100% |
| verify | 732–754 | ~97% |
| ↳ per-layer host | 712–734 | ~95% |
| ↳↳ `jobs` | 570–584 | ~76% |
| ↳↳ host `CPU` | 140–148 | ~19% |
| ↳ GPU-reach wait | 18–19 | ~2.4% |
| adapt join | 16–18 | ~2.2% |
| draft | 2.8 | ~0.4% |

Upstream `docs/DETAILS.md` (Profiling) defines the accounting: host wall times, bracketed parts inside verify, "other" is the residual. It does **not** define what `jobs` contains. This build logs no expert read time, so host-job composition and I/O wait are unmeasured.

**PB-3, disk attribution (partial).** Units are aligned to GiB (engine MB are decimal: ×10⁶/2³⁰). Phases are aligned to the single repair request:

| Arm | Engine file reads during the request (tiers delta, after a 20.2 GB launch warm-up) | System-wide OS reads, repair stage | Stage s | Difference |
|---|---|---|---|---|
| H1 | 122.2 GB = 113.79 GiB (56,172 blobs) | 114.02 GiB | 46.7 | +0.23 GiB |
| H2 | 122.2 GB = 113.82 GiB (56,182 blobs) | 114.05 GiB | 53.8 | +0.23 GiB |
| H3 | 121.3 GB = 113.01 GiB (55,708 blobs) | 113.28 GiB | 52.5 | +0.27 GiB |
| H4 | 122.7 GB = 114.27 GiB (56,469 blobs) | 114.49 GiB | 53.0 | +0.22 GiB |

What this shows and what it doesn't:
- The OS counters are system-wide (all processes) and cover the whole repair stage: prefill (about 10 s), decode and request overhead.
- Close agreement is **consistent with** the engine's expert-file reads being mostly physical. It cannot show that every logical expert read was physical, and it cannot exclude page-cache hits offset by other processes' reads.
- The engine counter is per request, not per phase, so decode-only bytes and decode-only bandwidth are **not measured**.
- Stage-average read rate (D): 113–114 GiB ÷ 46.7–53.8 s ≈ 2.1–2.4 GiB/s, against the 3.29 GiB/s QD4 calibration. That averages prefill and decode together.
- An earlier per-window figure of "≈ 2.9 GiB/s during decode" combined counts that do not share a phase window. It is withdrawn.
- PB-2 whole-arm figures (multi-request agent runs, launch included) are 584/651/674 GiB system reads against 564/628/650 GiB engine file reads (605.7/674.4/698.4 GB). They are reported, not used for attribution.

**Interpretation (hypothesis, not finding):**
- SSD read bandwidth is the leading hypothesis for decode on this path. It is not shown to be the exclusive bottleneck.
- Host CPU expert compute (about 19% of the window) and the unexplained `jobs` time may also bind.
- RAM-tier and page-cache effects remain open.
- The drafter's own time is small (<1% of the window).

### PB-2: suffix-only (`--drafting off`) vs DFlash2, shift-roster agent

| Arm | Decode tok/s | Accept % | GPU hit % | Slots | File MB/token | Requests | Agent s | Hidden checks (executable) | Min avail RAM |
|---|---|---|---|---|---|---|---|---|---|
| S1 DFlash2 | 4.62 | 84.9 | 21.4 | 414 | 586 | 5 | 302 | 12/12 | 4.70 GiB |
| S2 suffix | 4.16 | 72.8 | 30.1 | 759 | 610 | 6 | 349 | 12/12 | 4.53 GiB |
| S3 suffix | — | — | — | — | — | — | — | — | skipped (admission), not imputed |
| S4 DFlash2 | 4.65 | 81.9 | 19.9 | 414 | 604 | 6 | 324 | 12/12 | 3.90 GiB |

Every completed arm had Hermes exit 0, public tests fail→pass, hidden checks 12/12 (executable acceptance), protected files unchanged, nothing outside the editable files and no timeout.

**Result (M+E, preliminary, unbalanced: suffix n=1, DFlash2 n=2):**
- Suffix-only decoded 4.16 tok/s against 4.62/4.65 for DFlash2, and its agent wall time was longer (349 s vs 302/324 s).
- Without the drafter, GPU slots rose 414→759 and the hit rate about 20%→30%, yet file MB per generated token did not fall (610 vs 586/604).
- A plausible explanation is that DFlash2's ~4-token verification windows share expert reads across tokens. That is a hypothesis to test by modelling windowed expert unions, not a measured mechanism.
- DFlash2 stays default. No claim that suffix-only is worse in general.

**Memory margin:**
- S4's minimum available RAM was 3.90 GiB against the 3.5 GiB reserve, and the supervisor raised no warning.
- Existing thresholds are unchanged. As a conservative operating margin, start any future 4 GiB arm with at least 14 GiB available, not just the 13.5 GiB admission threshold.

### Follow-ups (offline planning only; no live work authorized)

1. **PB-6** (#20): the PB-1 numbers are aggregate targets only: about 21.8 CPU experts, 8.6 VRAM hits and 1.6 PCIe per layer-window, about 2.2 MB per file blob (113.8 GiB ÷ 56.2K blobs). They are **not trace-backed calibration**. #20 still needs:
   - a captured route trace and profile;
   - a receipt written by tooling;
   - hashes of the parsed bytes;
   - a validated measurement source.

   Replay should model windowed expert unions.
2. **PB-11** (new, offline): cost-aware window sizing (PR #51 P1), to be designed against windowed-union replay before any live arm is proposed.
3. **Attribution gaps** to close when live work is next authorized: per-process, decode-only read bytes; read wait time; what `jobs` contains; an overhead estimate with more repeats.
4. **PB-5 and PB-4** stay as planned and unrun. RAM-tier effects are open.
