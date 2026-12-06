# R02 / R03 / R04: SSD-native inference, expert caching, trace replay and CPU/GPU split

Status: **research**. External sources were read on 2026-12-05 (level C for repository and docs reads, D for reported numbers). Local facts come from the [installed capability audit](installed-capability-audit.md) (level B) and receipts (A).

## 1. Problem statement on this machine

Qwen3.8-Flash-Next IQ3_XXS is 75.8 GB in total, with an expert pack (`experts.bin`) of 42.9 GB. The machine has 32 GB RAM (~31.4 GiB usable), an 8 GiB GPU and NVMe at 4.13 GB/s (1 MiB reads, QD4, engine calibration). The model has 48 layers, 512 experts, top-10 routing and ~6B active parameters. Every decode token touches 480 expert slots. Anything not in VRAM or RAM is an SSD read. Two measured points mark the current operating range:

- **Decode is 5.3–7.2 t/s, SSD-bound on missed experts.** With a resident RAM budget, prefill on short repairs is 32–54 t/s (docs/status.md, level A).
- **Long prefill on a model with a tiny host cache becomes a read storm.** In the Qwen3.6 InferSSD trial at a 1,582 MiB host budget, 1.46 TB of reads were recorded system-wide (level A).

The lever is therefore **bytes read per useful token**. Three things reduce it: a better hit rate (R03), fewer re-reads of identical prompt prefixes (R06), and moving compute to where the bytes already are (R04).

## 2. Systems compared

| System | Licence | Windows | Fits Flash-Next IQ3_XXS GGUF? | Mechanisms worth knowing | Verdict |
|---|---|---|---|---|---|
| **Strata** (installed 0.2.24 / engine 0.1.72; upstream 0.2.28 on 2026-12-05) | See repo | Native (in use) | Yes (verified) | Profile-ranked hot experts in VRAM; `--resident-budget-gib` RAM tier with `--mmap-experts`; adaptive swaps (`--adapt-*`, `STRATA_ADAPT_FETCH`, `STRATA_RAM_ADAPT`); `--pcie-frac` CPU-vs-copy split; DFlash2; prompt checkpoints and conversation parking | **Keep as primary.** Releases 0.2.25–0.2.28 do not mention Flash-Next changes. Upgrading is optional and needs a matched A/B (EXP-10). |
| **InferSSD** (installed 261203.454) | See repo | Native (in use) | Not currently our Flash-Next path | Typed placement cost model with receipts, next-layer prefetch, prefill lookahead, host/VRAM budgets, `--ssd-telemetry`, `--ssd-decode-probe`, llama.cpp caches | **Keep as control and as the Qwen3.6 / Gemma engine.** Its telemetry and probe are measurement assets. |
| **llama.cpp mainline** (v1.1.1, 2026-12-04) | MIT | Native | Yes (GGUF), via mmap page faults | `-cmoe`/`-ncmoe`, `-ot`, **`--moe-cache-mib`** (GPU LRU cache for host experts, ≤32-token batches; PR #29887, fix #33133), `--moe-cache-cpu-share`, `-lm dio` | **Benchmark as an independent baseline (OPP-15).** The author reports Flash-Next Q4_0 at 25→41 t/s on an RTX 4090 + EPYC (level D, Linux, model fits in RAM). Here the model does not fit in RAM, so misses become page faults. Expect much lower. |
| **Palm-Infra / mollm** (Tencent, Apache-2.0) | Apache-2.0 | **No** (macOS, Linux) | No: NVFP4 experts in its own package format | Shared cross-layer cache instead of per-layer quotas (reported 89.3 % vs 74.5 % hits on Qwen3.5-122B); recycles already-executed layers first; "least-stale" eviction; next-layer predicted prefetch; merged `pread` workers | **Study only.** Running it would need a Linux host and a converted second copy of the weights, both prohibited. Its eviction ideas feed the R03 simulator. |
| **SSD-LLaMA** (arXiv 2609.18110) | Paper CC BY-NC-ND; **no code found** | Linux (io_uring) | n/a | One aligned gate-up-down block per expert, read with a single O_DIRECT request through persistent io_uring workers into pinned buffers; VRAM evicts by frequency then recency, RAM by LRU; rANS compression of cold experts decoded on the GPU | **Study.** Windows equivalents are IoRing or overlapped unbuffered reads. The InferSSD release notes cite IoRing, so the mapping already exists in the engine. |
| **moe-cache** (MIT, llama.cpp patch set) | MIT | Yes (Vulkan/AMD focus) | GGUF | RAM cache that tracks free RAM, on by default on Windows | **Study** the Windows free-RAM tracking for admission ideas. |
| **llama-moe-cache "FATE"** | AGPL-3.0 + commercial | Unknown | GGUF | GPU LRU pool, cross-layer and temporal prediction, prefetch stream | **Study only.** The licence is a concern, and prompt eval regressed 56→4 t/s. |
| FlexGen | Apache-2.0, archived | — | No (OPT only) | LP placement for large batches | Reject (throughput-oriented, batch ≫ 1). |
| PowerInfer | MIT | Yes | No (ReLU-family only) | Hot/cold neuron split | Reject for direct use. The principle is already in Strata's profile. |
| HOBBIT (arXiv 2411.01433) | No code released | — | — | Low-precision substitutes for missed experts | Study only. It changes outputs, so it needs a quality gate; this is close to pruning in effect. |

Academic background (level D, see the [academic atlas](../academic-atlas.md)) includes LLM in a Flash, MoE-Infinity, ProMoE, Fiddler, AdapMoE, Pre-gated MoE, Mixtral-offloading, Klotski and FlashMoE.

## 3. R03: expert caching and offline trace replay

**Why offline.** Every live cache A/B takes a supervised engine run of 10–40 minutes and competes with the implementation agent for the lease. A trace of routed expert IDs per layer and token lets a simulator evaluate dozens of policies and budgets in seconds, with no engine. Only the winners need a live arm.

**Trace sources (installed, not yet exercised):**
1. Strata `STRATA_ROUTE_DUMP` and `STRATA_ROUTE_STATS` (research switches; the register says "dump switch for routing analysis"). `STRATA_TRACE_ADAPT` covers the adaptive tier.
2. InferSSD `--ssd-telemetry` **without** `--ssd-no-layer-events`. Our runs currently record settings only.

The format of both is unverified (level E). EXP-04 step 1 is to capture a short trace on a 4K repair prompt and document the schema.

**Simulator design (proposed, OPP-16, pure Python, offline):**
- Input: `(token, layer, [expert ids])` rows, the per-expert byte size from the GGUF/pack index, and tier capacities: VRAM slots, RAM GiB, page cache treated as unknown.
- Policies: LRU, LFU, LFU-with-decay (Strata `--adapt-decay` style), ARC, profile-static (Strata today), shared-vs-per-layer quotas (Palm-Infra), executed-layer-first recycling, next-layer prefetch with an oracle and with a 1-layer-lag predictor, and Belady (the optimal upper bound).
- Output: hit rate per tier, bytes read per token, and predicted ms/token = misses × (bytes / measured drive GB/s) + CPU compute share. Calibrate against one live run (the predicted-vs-measured error must be ≤ 20 % before using it for decisions).
- Acceptance: the simulator reproduces the hit rate the live engine reports for the same trace to within 5 percentage points.

**What it should answer first:**
1. How far is today's static-profile + adaptive policy from Belady at the same budget? If within 10 %, stop: caching policy is not the lever.
2. What is the marginal hit rate per extra GiB of RAM tier? This feeds the admission policy and tells whether freeing 2 GiB (for example, by KV precision) is worth it.
3. Do coding traces have a stable hot set across tasks (pinning works) or a task-specific one (adaptation matters)?

## 4. R04: heterogeneous CPU/GPU execution

The relevant knobs are `--pcie-frac` (copy missed experts to the GPU vs compute them on the CPU), `STRATA_PREFILL_CPU_SHARE*`, `--pool-cores`, and llama.cpp `--moe-cache-cpu-share` for a baseline. Facts:
- The laptop link is narrower than desktop x16. DETAILS.md says a narrow link favours a lower `--pcie-frac` (level C). The calibrated pinned link is 24.6 GB/s and pageable 12.9 GB/s (level A, engine calibration).
- The CPU is a Core Ultra 9 285H: 6 P-cores, 8 E-cores and 2 LP-E cores, 16 threads, no SMT. The default of one worker per physical core places workers on E- and LP-E cores whose throughput differs. A CPU pool stall was seen once in a 64K run and not reproduced in 12 launches (status.md).
- Decode on missed experts is SSD-bound. CPU vs GPU placement only matters for experts already in RAM.

Protocol EXP-06 sweeps `--pcie-frac` {auto, 0.25, 0.5} × `--pool-cores` {default, P-cores only `0-11:2`-style list verified against Task Manager numbering} on a fixed 4K repair prompt in deterministic mode where possible. It reports decode t/s, prefill t/s and supervisor peaks.

## 5. Recommendations (feed the register)

1. **Config first.** `--tune quick` (OPP-01), `--draft-conf 0.5` (OPP-12), a `--pcie-frac` sweep (OPP-13), and a bounded conversation cache (OPP-02). There are no code changes, and each has a rollback by flag.
2. **Measure before building.** Capture traces (OPP-05) and build the offline simulator (OPP-16) before considering any custom cache code.
3. **An independent baseline.** Benchmark llama.cpp `--moe-cache-mib` once (OPP-15), with a prior acceptance check that its mmap paging does not breach the supervisor's memory floor.
4. **No ports.** Palm-Infra and SSD-LLaMA are Linux-only or have no code. Their ideas enter via the simulator, and via upstream issues to Strata if the simulator shows a gain.
