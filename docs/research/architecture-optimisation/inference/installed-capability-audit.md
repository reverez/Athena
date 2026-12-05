# R01 / R02 / R06 local half: what the installed engines already offer

Status: **research, level B** (installed source, help text and settings register read on 2026-12-05; nothing below was launched for this audit). For evidence levels, see [README](../README.md#evidence-levels).

The audit asks one question: **what can Athena gain without new code?** It compares what `hermeslab/engine.py` passes today with what the installed engines accept.

## 1. Installed versions

| Component | Identity on disk | Notes |
|---|---|---|
| Strata control | `runtimes/strata-0.2.24/control/VERSION` = `0.1.72`, `COMMIT` = `70ac2f24647cbd6c645de9e8916ea30435aa9f86`, `BUNDLE.json` component `strata-control` | The folder is named after the release (0.2.24), but the control package carries its own version. Record both in receipts. The settings register lists `since` up to v0.2.23. |
| Strata engine | `0.1.72-windows-x86_64-cuda-cuda13` (from earlier launch receipts) | Includes DFlash2, MTP, the q36 engine path for Qwen3.6, the adaptive expert tier and the conversation cache. |
| Strata settings register | `control/data/settings-register.json`: 1,615 settings (research 659, opt-in 453, default 214, rollback 142, unsure 132, retired 15) | Each entry has a status, a `since` version, its code default, per-architecture engine defaults, the file/line that reads it and a note. **This is the authoritative local catalogue of knobs.** Use it before any upstream claim. |
| InferSSD | `runtimes/inferssd-261203.454/…/bin/inferssd-server.exe` (llama.cpp-based) plus the `inferssd.exe serve` wrapper | Typed `--ssd-*` settings, versioned settings with receipts, `--ssd-telemetry`, and llama.cpp's prompt-cache, checkpoint and n-gram speculation features. |

## 2. Strata: what hermeslab passes vs what exists

`Engine._qwen` (hermeslab/engine.py:75-90) launches:
`--context N --vision off --mtp off --drafting dflash2 --parallel 1 --tune skip --access local --gpu 0 --set conversation-cache-mib=0 [--set resident-budget-gib=N]`.

| Capability (installed) | Current use | What it does (source) | Opportunity |
|---|---|---|---|
| `--tune quick\|thorough`, `--retune`, `--tune-allow-small` | **`--tune skip`** | The tuner measures settings on this computer and stores the result per model and choices; later starts reuse it (`strata_cli/launch/cmd.py:133`, TERMINAL_LAUNCH.md). | OPP-01. One supervised `--tune quick` run under the lease. Compare the tuned preset with today's flags on the same probe. Strata's own optimiser costs nothing to try. The adjacent IDEA-023 (Optuna) is a fallback. |
| Conversation cache (`--conversation-cache-mib`, `STRATA_PARK_ASYNC`, `STRATA_CKPT_ASYNC`) | **Disabled (`=0`)** | Parks a conversation's state in RAM so the next turn does not re-read the whole prompt. With no flag, the engine sizes it to 40 % of the RAM free after load, capped at 8 GiB, and keeps a 2,560 MiB floor (`strata_control/conversation_cache_size.py:1-17`). It costs ~16.7 KB a token on Qwen (same source). | OPP-02 (**P0**). `=0` was chosen during the 2026-12-03 throughput comparison for memory safety (manifest.json:47). It means **every Hermes agent turn re-prefills the whole conversation**. A 32K-token session needs ~0.5 GiB of cache. A bounded value (512–2,048 MiB) under the supervisor is the cheapest multi-turn speed-up available. |
| Adaptive expert tier (`STRATA_ADAPT_FETCH`, `STRATA_ADAPT_ASYNC`, `STRATA_TRACE_ADAPT`) | Default | `STRATA_ADAPT_FETCH=2` is the **engine default for compute-capability 12.x cards with ≤16 GiB**, which covers the RTX 5070 Laptop (register note; upstream BW-9 reports decode +4 to +43 % and hit rate 54–62 %, level D). `=0` is the rollback. | Already on. Record it in receipts. A/B `=0` vs default once to get a local figure (level A). |
| `STRATA_RAM_ADAPT` (+ `_PROMPT_W`, `_PER_LAYER`, `_QUEUE`…) | Off | A RAM-tier adaptive cache. In the upstream A/B, `=8` made prefill slower (0.838×), so it is not a default. | Low priority. Only test it if trace replay (R03) shows RAM-tier misses dominate. |
| `STRATA_PIN_BY_NEED` | Off | Opt-in: pins experts by measured need. Offered as a tuner knob (`strata_control/tune_knobs.py:118`). | Let the tuner decide (OPP-01). |
| `--pool-cores LIST` | Default (one worker per physical core) | Experimental: pins CPU workers. On the Core Ultra 9 285H (6P + 8E + 2LP-E), worker placement is a known suspect for CPU pool synchronisation cost. | OPP-03 (R04). Run one P-core-only arm against the default. |
| `STRATA_PREFILL_CPU_SHARE` (+ `_NT`, `_MAX`, `_AUTO`) | Default (armed by architecture rules) | A CPU share of the prompt's expert work. On cc 12.0 cards the `_AUTO` link rule sets the limit and expert width. Upstream reports 4K prefill 2.2–4.3 s → 1.8 s on an x8 PCIe 4.0 link (level D). | Measure. Prefill is the dominant agent cost (WP-04 trial). |
| `--set prefill=N` | Not set | The prompt-batch size (the help text shows `prefill=65536`). | Part of the prefill sweep (protocol EXP-03). |
| `--deterministic` (`STRATA_DETERMINISTIC`, `STRATA_SPEC_FIXED`) | Off | Repeatable tokens; decode about 3 % slower (upstream). | Use it **for evaluation arms** where token identity matters (A/B of non-numeric flags), not in production. |
| `--draft-vocab cjk\|en\|…` | Not passed | Restricts which tokens the drafter may guess. Without the flag, Strata picks from the computer's languages; the documented default is `cjk`. | OPP-04. Check which one the launch log reports, and try `en` (English and code) for DFlash2 acceptance on coding prompts. |
| `--mtp`, `--drafting auto\|mtp\|dflash2\|off`, `STRATA_SPEC_*` | `--mtp off --drafting dflash2` | Speculation family. `STRATA_SPEC_ADAPT_*` and `STRATA_SPEC_COST` defaults vary by architecture. Strata keeps internal suffix speculation even with `--drafting off` (journal 2026-12-03). | R05. Measure acceptance length by task type before changing anything. |
| `STRATA_ROUTE_DUMP`, `STRATA_ROUTE_STATS`, `STRATA_TRACE_ADAPT` | Off | Undocumented research switches for routing analysis and adaptive-tier tracing (register: "dump switch for routing analysis"). | OPP-05 (R03). These are the trace sources for offline cache replay. The output format must be verified before relying on it (level E until read). |
| `STRATA_KV_GROW`, `--kv int8\|q4_0\|k8v4\|fp16` | Default | Grows the KV cache on demand (`_INIT` 16,384); KV precision. Upstream DETAILS.md: `--kv-grow` **requires every expert in RAM**, one GPU, an expert profile and the full KV in VRAM. | `--kv-grow` **does not apply** to Flash-Next here. KV precision (k8v4 / q4_0) could free RAM for the expert cache, but only behind a quality gate. |
| `--prompt-cache N`, `--prompt-cache-spread`, per-request `strata_prefix` | Defaults | Upstream DETAILS.md: up to 6 RAM checkpoints (~118 MB each) taken at assistant turns and every 16K tokens, reused only on an exact prefix match. `strata_prefix` pins a checkpoint at a document boundary (needs `--prompt-cache` ≥ 3). `--prompt-cache 0` also disables parking. | OPP-02 companion. Have the broker or Hermes request a `strata_prefix` at the end of the static system+tools block. |
| `--draft-conf`, `--pcie-frac`, `--adapt-every/-swaps/-decay`, `--adapt-async` | Defaults | Upstream issue #5807: on the same model and quant (Flash-Next IQ3_XXS), the auto step chose `--draft-conf 0.8`, which was 16.7 % slower than 0.5 because the slot estimate was calibrated on IQ3_S. The owner endorsed `0.5`. DETAILS.md says a laptop's narrow link favours a lower `--pcie-frac`. `--adapt-async` is opt-in and not bit-exact. | OPP-12 (`--draft-conf 0.5` A/B) and OPP-13 (`--pcie-frac` sweep). Both are config only. |
| `STRATA_ARENA_MMAP`, `STRATA_RESIDENT_*` | Default / launcher-managed | Expert storage and resident budget. `resident-budget-gib` is launcher-restricted to some quant formats (docs/research.md). | Covered by the existing admission policy. |
| `--plan`, `--save-preset` | Unused | `--plan` prints the resolved launch without starting. | Use `--plan` in hermeslab dry-runs and receipts (OPP-06: free, no inference). |

## 3. InferSSD: what hermeslab passes vs what exists

hermeslab's Gemma path (`Engine._gemma`) calls `inferssd.exe serve … --prompt-cache-mib 64`. The Qwen3.6 canary added `--set host.budget_mib=N`. The server accepts much more (`inferssd-server.exe --help`):

| Capability | Current use | Note | Opportunity |
|---|---|---|---|
| `--cache-ram N` (default 8,192 MiB), `--cache-prompt` | Wrapper sets a 64 MiB prompt cache | Server-side prompt cache of finished prompts, including the shared prefix. | Size it per model (R06). |
| `--cache-disk PATH` | Unused | "Keep the prompt cache in this directory instead of in memory … cached prompts, including the shared prefix of the leading system messages and tools, outlive the server" (help text). | OPP-07 (**P0**). A Hermes system prompt plus tool schema is ~10K+ tokens and is identical across sessions. A disk prefix cache removes that prefill on every engine start. It writes to SSD, so it counts against the supervisor's write budget. |
| `--checkpoint-branch-points`, `--ctx-checkpoints N` (32), `--checkpoint-every-n-tokens` (8,192) | Defaults | For recurrent/hybrid models (Qwen3.6 is hybrid Gated DeltaNet + attention), it stops prompt batches where prompts usually diverge (after the tool block), so the cached prompt keeps a checkpoint there. | Pair it with OPP-07 for Qwen3.6. Without a checkpoint at the divergence point, a hybrid model cannot reuse a partial prefix. |
| `--cache-reuse N` | 0 | Reuses KV chunks by shifting. Unsafe for recurrent state, so attention-only models only. | Gemma only, if at all. |
| `--slot-save-path` | Unused | Saves and restores a slot's KV. | An alternative to `--cache-disk` for explicit session checkpoints. |
| `--spec-type ngram-simple\|ngram-map-k\|ngram-mod\|ngram-cache\|draft-mtp`, `--lookup-cache-static/dynamic` | None | Training-free n-gram/lookup speculation needs no draft model. Coding edits repeat existing text heavily (SWE agents echo code). | OPP-08 (R05). Low risk: lossless verification. Measure acceptance on replayed coding transcripts. |
| `--ssd-telemetry FILE` (without `--ssd-no-layer-events`) | The wrapper writes `native-events.jsonl` per run; our runs hold **settings only** (2 lines, checked on run `27df9847…`) | With layer events, this is the InferSSD trace source for R03. | OPP-05 (with the Strata route dump). |
| `--ssd-decode-probe` | Unused | Loads as for serving, runs every routed expert on the CPU sink and prints median wall/sink/dense time for 1..N+1 rows, then exits. | OPP-09. A cheap, bounded calibration of verify-window cost (feeds the R05 cost model) with no server. |
| `--ssd-prefetch-depth`, `--ssd-prefill-lookahead`, `--ssd-place-costs`, `--ssd-cpu-io-cpus` | Strategy-chosen (receipt in settings.ssd: depth 64, lookahead 1, I/O on CPU 15, drive 4.13 GB/s, link 24.64 GB/s) | Each value carries a receipt explaining why it was chosen. | Tune only after a trace shows which term dominates. |
| `--models-dir`, `--models-preset` | Unused | llama.cpp router mode: one server switches models. | R07 note. It overlaps the broker, but it lives inside one engine family only. |
| `--reasoning-budget N` | Unused | Caps thinking tokens. | R10. Bound Qwen3.6 thinking per step class. |
| `--metrics`, `--slots` | `--slots` default on | Prometheus metrics and per-slot state. | Broker telemetry (R07). |

## 4. Local facts that shape the research

- **Prefill dominates agent wall-time, not decode.** The WP-04 trial (experiments/qwen36-trial-20261205-204304) timed out on parcel-ledger. A 1,582 MiB host budget produced ~1.46 TB of reads, and Hermes saw an APIConnectionError followed by a retry. Every repeated prefix re-read costs SSD time (level A for the observation; the cause split is level C/E).
- The Qwen3.6 tool canary passes with `tool_choice=required` or thinking on. With auto plus thinking off, it skips the tool (experiments/qwen36-canary-20261205-191730, level A).
- Measured link and drive figures from InferSSD's own calibration: drive 4.13 GB/s (1 MiB, QD4), pinned link 24.64 GB/s, pageable 12.85 GB/s (settings receipt, level A by the engine's own measurement).
- The hermeslab router (`hermeslab/router.py`) is rule-based. It covers step kind, loaded model, a free-RAM admission test and a fixed switch cost (`SWITCH_COST_S`: 35 s Qwen, 15 s Gemma). There is no cache state, prefix state or measured cost table yet. R07 builds on this, without replacing it.
- Context collection (`hermeslab/context.py`) is deterministic: a file tree, README, test commands and smallest-files-first contents up to 30,000 characters, plus a BM25 chunk retriever. There is no symbol graph yet (R09).
- The sandbox (`hermeslab/sandbox.py`) is a Job Object (memory, process count, kill-on-close), a credential-stripped environment and proxies to a dead port. There is no filesystem ACL or token restriction and no firewall rule (R11).

## 5. Gaps this audit could not close (and why)

- The trace format of `STRATA_ROUTE_DUMP` / `STRATA_ROUTE_STATS` and InferSSD layer events: reading it needs a launch (blocked: no engine starts outside the lease) or the upstream source (R03 agent). Level E until confirmed.
- Whether `--draft-vocab` resolves to `cjk` or `en` on this machine: it is printed at launch, and the next supervised start can record it.
- The real memory overhead of the conversation cache and `--cache-disk` writes on this workload: a protocol (EXP-02, EXP-05), not an assumption.
