# Evidence index — 2026-12-03

Curated snapshot; raw receipts and [journal](../reports/development-journal.md) are authoritative. Workloads differ; these are not a single controlled comparison.

| Evidence | Result and caveat |
|---|---|
| [Hardware](../config/hardware.json), [Qwen integrity](../config/qwen-verification.json) | Native environment and both independently verified shards |
| [InferSSD first generation](../experiments/qwen-first-generation.json) | 95 correct, 0.916 decode t/s, 28.08 s wall |
| [Warm diagnostic](../experiments/qwen-warm-diagnostic.json) | 2.207 warm, 1.664 longer sequence |
| [Increased cache](../experiments/qwen-cachetrial-repeat.json) | 3/3; 1.281 t/s 51-token sequence; no demonstrated gain |
| [Strata baseline](../benchmarks/results/strata-registered-20261203/2026-12-03-community-rtx-5070-laptop-gpu-qwen3-8-flash-next-iq3-xxs/README.md) | 3/3, 7.30 t/s median, 9.284 s TTFT; long tests skipped |
| [Suffix baseline](../experiments/strata-off-4096-20261203-182214/) | 8.7/9.0 t/s, warmed English, 1024 tokens |
| [DFlash2](../experiments/strata-dflash2-4096-20261203-182728/) | 9.4/9.2 t/s, 1130/1251 accepted drafts, ~5% gain; quality ungraded |
| [Larger GPU cache](../experiments/strata-dflash2-4096-20261203-183322-slots720/) | 8.2 warmup, min 1.71 GiB, watchdog abort |
| [Gemma arithmetic](../experiments/rief-arithmetic-20261203-165342.json) | 3/3, 81.22–83.13 t/s |
| [Gemma retrieval](../experiments/rief-retrieval-20261203-170112.json) | 59,852 tokens, correct reference, 24.13 s |
| [Qwen Hermes](../experiments/strata-dflash2-65536-20261203-184250-hermes-q4_0/) | 7 calls, 2323 output, 1361.3 s requests, stall/restart, no final result |
| [Candidate audit](../experiments/hermes-64k-independent-candidate-audit.json) | Reviewed intermediate source 1116/1116 |
| [4K direct repair](../experiments/strata-dflash2-4096-20261203-191127-repair/repair-result.json) | 451 input/228 output, 104.11 s, 3.7 decode |
| [64K direct repair](../experiments/strata-dflash2-65536-20261203-192607-repair-q4_0/repair-result.json) | 456 input/239 output, 115.437 s, 3.4 decode; short actual input, different KV |
| [Gemma repair suite](../experiments/gemma-repair-suite-20261203-191935/suite-result.json) | Interval 5.453 s 1116/1116; topology 6.063 s 247/247; rolling 2.937 s 755/1135 |
| [Gemma retry](../experiments/gemma-repair-suite-20261203-192115/suite-result.json) | Rolling 6.094 s, 1135/1135 original and fresh-seed |
| [Strict synthesis](../experiments/gemma-verified-suite-20261203-192924/verified-suite.json) | 0/6 after two attempts, 26.125 s; format failures |
| [Natural synthesis](../experiments/gemma-verified-suite-20261203-193114/verified-suite.json) | 6/6 first attempt, 2406/2406, 15.33 s requests |
| [Sequential routing](../experiments/routed-20261203-193658/routing-summary.json) | Gemma 3.75 s, Qwen 56.297 s, 166.61 s wall; 721/721 |
| [Primary batch](../experiments/strata-dflash2-4096-20261203-194325-primary-batch/primary-batch-result.json) | 2/2, 1442/1442, 156.313 s requests, 238.89 s supervised |
| [Physical I/O](../experiments/strata-dflash2-4096-20261203-194325-primary-batch/physical-io-summary.json) | 8 samples, 313 MiB/s median read, 0.65 writes, system-wide |

## Regression evidence
Routing state 10/10; statement interpreter 4/4; routed replay 6/6; batch replay 5/5. [Commands](operations.md). These are historical results; run again after changes. Native file-tools Hermes option not yet tested live.

## Interpretive corrections
Initial Strata report said expert pack deferred; pack was automatically created and reused. InferSSD larger-cache trial had telemetry sharing error; watchdog logging fixed and trial repeated. Original Hermes generated correct intermediate source but timed out. 64K configured is not occupied. Batch saves an extra launch by design; matched speedup unmeasured. Physical samples are not whole-run/per-model totals. Earlier Qwen standalone and coding decode rates are not comparable without controlling prompt and cache.
