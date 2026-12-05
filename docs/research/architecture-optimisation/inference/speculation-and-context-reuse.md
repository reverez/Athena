# R05 / R06: speculative decoding and prompt / state reuse

Status: **research**. External sources were read on 2026-12-05. Papers and repo text are level C/D. Local receipts are level A. See the [source registry](../source-registry.md).

## 1. R05: why DFlash2 gave only ~5 % here

**Local fact (A).** The DFlash2 run at 4,096 context (experiments/strata-dflash2-4096-20261203-182728) accepted 1,130 of 1,251 drafts, a high acceptance rate. Decode went from 8.85 to 9.30 t/s median, about +5 %. Quality was not graded.

**Leading explanation (D, from literature; not yet measured here).** Verifying a block of K draft tokens on a MoE target loads the **union** of the experts those K tokens route to. On an offloaded target every extra expert is a RAM or SSD read. The following papers report the effect at batch 1:

| Source | Finding |
|---|---|
| Cascade (arXiv 2506.20675) | Draft tokens raise data movement and verify time 2–3×. Speculation can slow MoE serving up to 1.5×. A utility metric (token gain ÷ verify cost) toggles speculation and tunes K, for +7–14 % over static K. |
| SpecFit (arXiv 2610.15417, Apache-2.0 code) | Qwen3-30B-A3B with experts in host RAM: **vanilla EAGLE-3 runs at 0.90× autoregressive**. Sizing the draft tree by expert-union cost gives 1.77–2.51×. |
| DraftExpert (arXiv 2607.24434) | Fixed-K verify costs 2.35–3.30× one step. Expert-aware truncation plus **prefetching the verifier's experts while drafting** brings it to 1.25–1.40×. Decode 1.45×, including a llama.cpp-from-flash test. |
| MoESD (arXiv 2505.19645) | Speculation is cheap at moderate batch, when all experts are active anyway. **This does not apply to batch 1.** |
| Cohere (arXiv 2610.38981) | Routing overlap between draft tokens lowers the union below independence. Fine-grained MoEs (512 experts) do better than predicted. Measured on H100 only, with no offload. |
| DFlash paper (arXiv 2602.06036) | MoE targets gain less per accepted token than dense targets (Qwen3-Coder-30B-A3B 3.5× vs dense 8B 4.2×). Default block 16. |

Flash-Next has 512 experts, top-10, 48 layers. With K draft tokens, the verify step can touch up to 10·K distinct experts per layer, against 10 for one decode token. Strata already adapts its windows (`STRATA_SPEC_ADAPT_*`, `STRATA_SPEC_COST` default on some architectures, `--draft-conf`). Upstream issue #5807 shows the window step misjudged on **this exact quant**.

**Actions (in order of cost):**
1. **Config (OPP-12):** `--draft-conf 0.5` A/B (EXP-07). Check which step the 8 GiB card picks.
2. **Measure (OPP-17):** expert union per layer at verify vs at decode, from the route dump (EXP-04 trace with drafting on). This turns the hypothesis into level A.
3. **Cost-aware window (upstream request):** if union growth is confirmed, propose a SpecFit/DraftExpert-style cap on expected new expert bytes to Strata, with our trace as evidence. Do not patch Strata locally (ADR-028).
4. **Training-free speculation for edits (OPP-08):** n-gram or lookup drafting (`--spec-type ngram-*` in InferSSD, and llama.cpp generally). Coding agents echo existing code, so acceptance can be high on rewrite steps. The union cost still applies, which keeps the draft length small (2–4).

## 2. R06: prompt, prefix and recurrent-state reuse

**Local facts.**
- A Hermes session's leading system prompt + tool schema is ~4.5K tokens with the `terminal-lean` variant and larger with the full toolset. It is identical across turns and across sessions of the same profile (B: profile files).
- Strata runs with `conversation-cache-mib=0`, so every turn re-reads the full history (B: engine.py:83). InferSSD runs with `--prompt-cache-mib 64` through the wrapper (B).
- Flash-Next and Qwen3.6 are **hybrid** models: Gated DeltaNet linear attention plus full attention. Recurrent state holds only one position, so **KV shifting (`--cache-reuse`) does not work**. Reuse requires a checkpoint at an exact prefix boundary (llama.cpp `server-context.cpp`: `n_swa_reuse` is forced to 0 for recurrent/hybrid models; level C).

**Mechanisms available without new code:**

| Engine | Mechanism | Granularity | Persistence |
|---|---|---|---|
| Strata | `--prompt-cache N` checkpoints at each assistant turn and every 16K tokens (~118 MB each); `--prompt-cache-spread`; per-request `strata_prefix` pins a checkpoint at a chosen boundary; `--conversation-cache-mib` parks whole conversations in RAM, with a disk folder `--conversation-cache-gb` | Exact prefix | RAM; disk for parked conversations |
| InferSSD / llama.cpp | `--ctx-checkpoints` (32/slot), `--checkpoint-every-n-tokens` (8,192), **checkpoints at the last user message**, `--checkpoint-branch-points` (stops where tool groups end), `--cache-ram`, **`--cache-disk`** (outlives the server), `--slot-save-path` | Exact prefix | RAM or disk |

**Design rules for Athena (proposed; ADR-027):**
1. **A byte-stable prefix.** The system prompt and tool list must be byte-identical across turns and sessions of a profile. No timestamps, cwd, or random IDs in the leading block. CacheRouter (arXiv 2608.22708) measured 96.4 % vs 90.9 % hit rate from keeping the main tool list fixed. Dynamic or long-tail tools go after the stable block or through a separate path.
2. **Checkpoint where the prefix ends.** For Strata, set `strata_prefix` to the end of the system+tools block (broker-injected). For InferSSD, use `--checkpoint-branch-points`, and lower `--checkpoint-every-n-tokens` below the prefix length if needed.
3. **Turn on bounded history reuse** (OPP-02, EXP-02). Size it from measured per-token state cost, not defaults.
4. **Persist the static prefix** across engine restarts (OPP-07, EXP-05) with `--cache-disk`. Strata has no equivalent for the prefix, only conversation parking to disk. Engine restarts are frequent under the one-engine lease, so this is where the savings are largest.
5. **Order context by volatility** (D4): static prefix → repo map → working set → history → latest tool output.

**Studied but not adopted:**
- SGLang RadixAttention: not native on Windows (maintainer: no). Design reference only.
- Marconi (arXiv 2411.19379): the first prefix cache for hybrid models. It admits only states likely to be reused and evicts by FLOPs saved. It informs which checkpoints to keep if memory forces a choice.
- KVFlow (agent-step-aware eviction).
- KVCOMM: offset-adjusted KV reuse, attention-only, so not applicable to recurrent state.

## 3. Expected interplay

Prefix reuse and conversation parking cut **prefill** bytes. Expert caching cuts **decode** bytes. Speculation trades decode steps for verify bytes. These need separate measurements (EXP-02/05, EXP-04, EXP-07/08). Report them separately before combining, because the gains are not additive: a warmer expert cache also cheapens verify.
