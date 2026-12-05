# Research atlas

External claims below were identified in earlier project research, not freshly verified in this documentation pass. Recheck source versions, hardware, methodology, licensing and compatibility before using them. Distinguish reported findings from local reproduction.

## Primary quantization
Qwen model: https://huggingface.co/Qwen/Qwen3.8-Flash-Next
GGUF: https://huggingface.co/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF
GSQ and RCO: https://arxiv.org/abs/2604.18556 and https://arxiv.org/abs/2605.00649

| Quant | Approx total download | Reported limited evaluation mean |
|---|---:|---:|
| BF16 | 354 GB | 93.12 |
| IQ3_S | 83.6 GB | 93.26 |
| IQ3_XXS | 75.8 GB | 92.57 |
| IQ2_XS | 68 GB | 89.16 |
| Q2_0 | 66.4 GB | 89.07 |

These averages do not establish agentic retention. IQ3_XXS is the verified baseline. Avoid the expert-pruned variant; compare alternate quants only with independent quality and latency gates.

## Native inference and architecture alternatives
InferSSD (https://github.com/wici-ai/inferssd): native IoRing, typed cache budgets, CUDA; installed control and legacy baseline. Strata (https://github.com/Niko1221/Strata): current Qwen engine, adaptive GPU cache, mmap, speculative decoding and CPU/GPU expert execution. AirLLM (https://github.com/lyogavin/airllm): illustrates fit via layer streaming, not necessarily productive performance.

Qwen-tin (https://github.com/tin-hat/Qwen-tin): Linux architecture reference on a reportedly comparable RTX 5060 laptop, 8 GB VRAM, 32 GB RAM, IQ3_S full experts. Reported 18–24 t/s short chat, ~14 extended agent, ~16.5 hot; ~199 short-chat prefill, ~460–489 large document prefill. Not reproduced here; workloads/quant/OS differ. Reported ~24 GiB RAM expert cache, 2–3.3 GiB GPU banks, 3.3 GiB dense GPU, predictive next-layer prefetch, direct SSD I/O, dedicated readers, CPU/GPU cooperation, CUDA VMM, large prompt batches and sparse n-gram lookup. Reported ~96% cache hits under favorable conditions. Windows cannot assume equivalent free RAM.

Port study: map direct-I/O primitives to Windows IoRing/overlapped I/O; identify cache admission/eviction, expert prediction, overlap, staging and prefill mechanisms; assess integration cost and license. Prototype one bottleneck before a full port. Strata launcher resident-budget-gib is restricted to UD-Q4_K_XL and UD-IQ4_XS; not directly supported for IQ3_XXS. Forcing full residency is inappropriate for current memory.

## Literature map
| Reference | Application |
|---|---|
| LLM in a Flash https://arxiv.org/abs/2312.11514 | Storage locality |
| Fiddler https://arxiv.org/abs/2402.07033 | Hybrid MoE compute |
| MoE-Infinity https://arxiv.org/abs/2401.14361 | Expert cache |
| ProMoE https://arxiv.org/abs/2410.22134 | Predictive routing |
| Klotski https://arxiv.org/abs/2502.06888 | Batch expert reuse |
| FlashMoE https://arxiv.org/abs/2601.17063 | Flash pipeline |
| AWQ https://arxiv.org/abs/2306.00978 | Quantization |
| KIVI https://arxiv.org/abs/2402.02750 | KV compression |
| RouteLLM https://arxiv.org/abs/2406.18665 | Quality/cost routing |
| FrugalGPT https://arxiv.org/abs/2305.05176 | Cascades |
| Agentless https://arxiv.org/abs/2407.01489 | Deterministic engineering workflows |
| SWE-agent https://arxiv.org/abs/2405.15793 | Agent tools |
| Magentic-One https://arxiv.org/abs/2411.04468 | Multi-agent coordination |
| MemGPT https://arxiv.org/abs/2310.08560 | Persistent context |
| Test-time compute https://arxiv.org/abs/2408.03314 | Reasoning quality vs tokens |

Add source title/date, URL, method, reported finding, hardware, limitations, hypothesis and test link. Do not confuse literature claims with achieved lab capabilities.

## Candidate models (research, not download approval)
| Candidate | Rationale / gate |
|---|---|
| Swift1.5 Qwen Flash-Next | https://huggingface.co/ukisai/Swift1.5-Qwen3.8-Flash-Next ; reported fewer thinking tokens/~1.8x evaluation speed; compatibility and real quality unknown |
| Inkling 2 Mini | https://huggingface.co/ISTA-DASLab/Inkling-2-Mini-GSQ-RCO-GGUF ; ~26.2B distinct, IQ3_S ~11.43 GB; loop compute and runtime support |
| Ornith 35B | https://huggingface.co/ornith-ai ; intermediate agentic tier candidate; measure actual support, memory and quality |
| DaisyRose 27B, Qwen3.8 27B | Dense intermediate alternatives; offload latency |
| Qwen3.6 35B-A3B, Gemma 4 26B-A4B | Sparse intermediate alternatives; native support |
| Qwen3-Coder-Next, GPT-OSS 20B/120B | Coding/agent candidates; actual task costs |
| Ling3.2 Air, Step3.5 Flash | Larger MoE alternatives; active compute and storage |
| Ternary Bonsai 2.5 27B | Specialized quant, small reported storage; verify runtime/quality/license |
| 400B–700B+ models | Stretch research; not current priority |

## Open questions
Which bottleneck dominates: CPU pool synchronization, GPU compute, PCIe, physical reads, mapped-file faults, or interaction? Can partial RAM caching help short prompts? Does DFlash2 help realistic coding enough to justify memory? Can an intermediate model dominate Qwen in useful-work latency? How can Hermes consume verified workflows through supported extension points? Add each new hypothesis to [ideas](ideas/README.md) with an experiment and acceptance threshold.

## Model ecosystem research extension — 2026-12-03

See [reviewed model ecosystem registry](model-ecosystem/candidates.md), [evidence reconciliation](model-ecosystem/reconciliation.md) and [model selection plan](model-ecosystem/experiment-plan.md). LFM3-1.7B controller and Qwen3.6-35B-A3B intermediate reasoning are P0 research leads; MiMo 9B, Gemma 26B and LFM2.5-8B are challengers. Publisher evidence is not local validation. Keep existing Gemma and Flash-Next controls.


## Architecture optimisation research — 2026-12-05

See [architecture optimisation research](research/architecture-optimisation/README.md) for the source-level pass over R01–R12 (installed Strata/InferSSD capabilities, expert caching and trace replay, speculation on offloaded MoE, prefix/state reuse, broker, Hermes, repository context, Windows sandboxing). Its [academic atlas](research/architecture-optimisation/academic-atlas.md) extends the literature map above.
