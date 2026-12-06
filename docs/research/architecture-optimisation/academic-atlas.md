# Academic atlas (Deliverable C)

Reported results are **level D**: they come from the authors' hardware, never ours. This page extends the [research atlas](../../research.md#literature-map) without repeating its entries.

| Area | Paper (arXiv) | Mechanism | Reported hardware / result | Code | Use for Athena |
|---|---|---|---|---|---|
| Expert offload | MoE-Infinity 2401.14361 | Activation-trace-matched cache replacement + prefetch for batch-1 | 3.1–16.7× lower latency vs vLLM/Ollama etc. (hardware not in abstract) | Apache-2.0 | Simulator (OPP-16) |
| Expert offload | Fiddler 2402.07033 | Per-expert choice: CPU compute vs PCIe copy + GPU, from start-up latency measurements | Mixtral fp16 on RTX 6000; 1.26× batch-1 | Apache-2.0 | Matches `--pcie-frac`; EXP-06 |
| Expert offload | FlashMoE 2601.17063 | Small MLP trained on Belady labels for SSD expert eviction | RTX 5070 Ti, 7.4 GB/s NVMe; +21 % hits vs LRU on OLMoE, only ~+7 % throughput on Qwen3-30B-A3B | Not found | Policy candidate in the simulator |
| Expert offload | SSD-LLaMA 2609.18110 | One aligned block per expert, O_DIRECT via io_uring, RAM LRU, rANS cold experts | RTX 5090 32 GB, PCIe 5; prefill 1.5–4.2×, decode 2.1–15.6× | Not found | I/O layout ideas; Windows = IoRing |
| Expert offload | HOBBIT 2411.01433 | Low-precision substitutes on miss | Up to 9.93× (edge devices) | Not released | Rejected (changes outputs) |
| Expert offload | Bevy 2611.04794 | Interleave concurrent requests; run-ahead reveals experts | Up to 3.46× llama.cpp at 2–16 requests; batch 1 not evaluated; Qwen3.6-35B-A3B | Not found | Warning: prefetch precision falls as the cache grows |
| Expert offload | ProMoE 2410.22134, AdapMoE 2408.10284, Klotski 2502.06888, MoE-Lightning 2411.11217, fMoE 2502.05370, DALI 2602.03495, PreScope 2509.23638 | Learned or correlational prefetch, adaptive gating, pipeline scheduling | Various | Some | Simulator policy ideas only |
| Neuron offload | PowerInfer 2312.12456 | Hot/cold neurons GPU/CPU | 11.69× on RTX 4090 (ReLU models) | MIT | Principle only |
| Offload, batch | FlexGen 2303.06865 | LP placement GPU/CPU/disk, 4-bit | OPT-175B 1 t/s at batch 144 | Apache-2.0 (archived) | Rejected |
| Speculation | DFlash 2602.06036 | Block-diffusion drafter conditioned on target features | > 6× lossless on H200; MoE targets gain less | MIT | Installed via Strata DFlash2 |
| Spec on MoE | Cascade 2506.20675 | Utility-driven on/off and K per request | Verify 2–3× data movement; +7–14 % vs static K | Not found | Cost-aware window (OPP-17) |
| Spec on MoE | SpecFit 2610.15417 | Draft tree sized by expert-union cycle cost | Vanilla EAGLE-3 0.90× AR with offloaded experts; 1.77–2.51× with SpecFit | Apache-2.0 | Upstream proposal evidence |
| Spec on MoE | DraftExpert 2607.24434 | Expert-aware truncation + verifier-expert prefetch while drafting | Verify 2.35–3.30× → 1.25–1.40×; 1.45× decode incl. llama.cpp from flash | Not found | Same |
| Spec on MoE | MoESD 2505.19645 | Spec cheap when all experts already active (moderate batch) | 2.29× on Qwen2-57B-A14B | — | Not applicable at batch 1 |
| Spec on MoE | Cohere 2610.38981 | Draft-token routing overlap shrinks the union | Fine-grained MoEs gain more than predicted (H100) | — | Offsets union cost partly; measure |
| Prefix reuse | SGLang RadixAttention 2312.07104 | Radix-tree KV with LRU leaves | 50–99 % hit rates (A10G/A100) | Apache-2.0 | Design reference (not Windows) |
| Prefix reuse | Marconi 2411.19379 | Hybrid-model prefix cache: admit likely-reused SSM states, FLOP-aware eviction | 4.5–34.4× hit rate vs extended vLLM/SGLang | Repo exists | Checkpoint retention rule |
| Prefix reuse | CacheRouter 2608.22708 | Fixed main tool list + side router for long-tail tools | 96.4 % vs 90.9 % hit rate | Not found | ADR-027 byte-stable prefix |
| Agent KV | KVFlow 2507.07400, KVCOMM 2510.12872 | Step-graph-aware eviction; offset-adjusted shared KV | 1.83–2.19×; 7.8× TTFT (H100) | KVCOMM repo | KVCOMM is attention-only; not applicable to hybrid |
| Routing | RouteLLM 2406.18665, FrugalGPT 2305.05176 | Preference-trained routers; LLM cascade with an acceptance scorer | Up to 85 % / 98 % cost reduction (cloud prices) | Apache-2.0 / — | Cascade with deterministic verifiers |
| SWE workflow | Agentless 2407.01489 | Localise → sample patches → regression/reproduction tests → vote | 32 % SWE-bench Lite at $0.70 | MIT | OPP-19 |
