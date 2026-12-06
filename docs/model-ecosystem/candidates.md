# Candidate registry

## Evidence taxonomy
A = locally reproduced on AC-Laptop with receipts; B = publisher model card/technical report; C = independent experiment with method/hardware; D = community report; E = engineering hypothesis. Repository existence and published values can be verified as B, not promoted to A. A reported weight-file size is not peak memory. All new models are uninstalled/unvalidated for this lab.

| Priority | Model / role | Approx weight size (research lead unless verified below) | Evidence / required gate |
|---|---|---|---|
| Control | Gemma 4 E4B QAT Q4_0 | 5.155 GB verified | A: three bounded repairs passed after retry; retain |
| Control | Qwen3.8-Flash-Next IQ3_XXS | 75.840 GB verified + derived pack | A: slow real coding; retain deep comparison |
| P0 | LFM3-1.7B — controller | ~1 GB Q4 | B: strong tool benchmarks; test native backend, tool parser, safe routing, CPU contention |
| P0 | Qwen3.6-35B-A3B — everyday reasoning | 18 GB UD-IQ4_NL | B: quant listed; E: physical residency and default-model suitability |
| P1 | MiMo-V2.6-Distill-Qwen-9B — coding specialist | ~5.23 IQ4_XS / 5.84 GB Q4_K_M | B: agentic SFT results; test verbosity, parser, actual memory |
| P1 | Gemma 4 26B-A4B — reasoning/writing | ~16.8 GB Q4_K_M | B: official model exists; compare against 35B |
| P1 | LFM2.5-8B-A1B — fast tools/specialist | ~4.8 GB Q4 | B: 8.3B total/1.5B active; actual coding and throughput unknown |
| P1 | Qwen3.5-9B — MiMo control | quant dependent | D/E: compare distillation with identical harness |
| P2 | Qwen3.5-4B — E4B challenger | quant dependent | E: structured tasks and memory |
| P2 | Qwen3.8-27B — dense challenger | ~18 GB | E: dense offload latency may outweigh quality |
| P2 | LFM2.5-2.6B / Gemma 4 12B / GPT-OSS-20B | quant dependent | E: defer unless a measured gap remains |

## Source checks performed 2026-12-03

### LFM3-1.7B
Official: https://huggingface.co/LiquidAI/LFM3-1.7B
Announcement lead: https://huggingface.co/blog/LiquidAI/lfm3 ; paper identifier 2612.00514. The model card lists GGUF and supported llama.cpp-compatible builds. BF16 vLLM publisher table confirms BFCL V4 71.39 vs Gemma E4B 48.25, ToolSandbox 80.36 vs 69.27, AutomationBench 41.29 vs 1.92, SWE-bench Verified OpenCode 43.40 vs 0.50 (Qwen3.5-9B 51.20). Benchmark harness and token budgets differ from lab. Publisher's edge tests use other devices and 32K context; not AC-Laptop. The exact Q4 filename/hash, native Windows build compatibility, parser/template, licensing and concurrency still require verification. Claimed 24-layer hybrid architecture and 22T training budget are handoff leads pending detailed architecture review. Test classification, JSON/schema, tools, refusal/approval boundaries, escalation and CPU latency while a larger engine is active. No direct replacement for deterministic code or permissions.

### Qwen3.6-35B-A3B
Official: https://huggingface.co/Qwen/Qwen3.6-35B-A3B
GGUF: https://huggingface.co/unsloth/Qwen3.6-35B-A3B-GGUF
Publisher table confirms SWE-bench Verified 73.4, Pro 49.5, Terminal-Bench 2.0 51.5, LiveCodeBench v6 80.4, GPQA 86.0, AIME26 92.7, MMLU-Pro 85.2. SWE Pro used refined tasks and internal agent scaffold; Terminal-Bench used Harbor/Terminus-2 and large time/context budget. Do not compare to unrelated harnesses as if matched. GGUF listing confirms approximate decimal GB: UD-IQ4_XS 17.7, UD-IQ4_NL 18.0, UD-IQ4_NL_XL 19.5, UD-Q4_K_M 22.1, UD-Q4_K_XL 22.4, UD-Q5_K_M 26.5. Verify actual file list, shard count, revision, hash and runtime tensor support before any acquisition. 35B total/~3B active motivates the trial; physical RAM/VRAM residency and no recurring disk reads must be measured, not assumed. Community 25–43 t/s claims are unattributed leads, no local prediction. Proposed first quant UD-IQ4_NL only if supported.

### MiMo-V2.6-Distill-Qwen-9B
Official: https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Distill-Qwen-9B
GGUF lead: https://huggingface.co/bartowski/MiMo-V2.6-Distill-Qwen-9B-GGUF
Publisher card confirms supervised fine-tuning of Qwen3.5-9B, 77.4B total weighted mixture tokens (27.2B loss-bearing); SWE Verified 61.1 vs 60.0 (avg@3), Pro 44.6 vs 32.0 (avg@3), Terminal-Bench 2.1 37.1 vs 27.0, AutomationBench 30.3 vs 5.0, Toolathlon 35.2 vs 25.9 (avg@1). These are checkpoint evaluations, not local quant results. Handoff lists IQ4_XS 5.23, Q4_K_M 5.84, Q4_K_L 6.20, Q5_K_M 6.88, Q6_K 7.79 GB; sizes/backend not rechecked. Unattributed community timeout/syntax/verbosity counterexample remains a lead. Test output length, tool turns, recovery and paired task success vs base 9B and Gemma.

### Gemma 4 26B-A4B
Official: https://huggingface.co/google/gemma-4-26B-A4B-it (exists). Qwen publisher comparison reports LCB v6 77.1, GPQA 82.3, AIME26 88.3, MMLU-Pro 82.6; weaker coding-agent results in Qwen scaffold. Not definitive for Hermes. ~16.8 GB Q4_K_M and reported 46.6 t/s on RTX5070 laptop are leads requiring exact quant and original independent/community source. Evaluate writing, reasoning, code and memory in same harness.

### LFM2.5-8B-A1B
Official: https://huggingface.co/LiquidAI/LFM2.5-8B-A1B . Corrected from rounded handoff: 8.3B total / 1.5B active, 24 hybrid layers. Publisher lists GGUF/ONNX and recommends tools/structured outputs; cautions against heavy programming without retrieval. Optional DSpark drafter is a research lead, not installed or needed for initial baseline. Check license, actual quant size, native backend, context memory, actual throughput. Active count alone is not speed.

### GPT-OSS-20B (2026-12-06)
Read-only WP-13 check: [gpt-oss-20b-compatibility.md](gpt-oss-20b-compatibility.md). Bundled llama.cpp has implementation evidence; no verified Athena launch path. Pinned candidate: `ggml-org/gpt-oss-20b-GGUF` @ `41e8a94d…`, `gpt-oss-20b-MXFP4.gguf`, 12,109,566,624 B. Not downloaded; no promotion or trial authorization.

## Secondary source leads (not rechecked this pass)
https://huggingface.co/Qwen/Qwen3.5-9B ; https://huggingface.co/Qwen/Qwen3.5-4B ; https://huggingface.co/Qwen/Qwen3.8-27B ; https://huggingface.co/LiquidAI/LFM2.5-2.6B ; https://huggingface.co/google/gemma-4-12B-it ; https://huggingface.co/openai/gpt-oss-20b . Existing [research atlas](../research.md) also lists Swift, Inkling, Ornith and other candidates. Do not download indiscriminately.

For every candidate update record retrieval date, source URL, publisher, exact revision, model and quant license, tensor metadata, file size/hash, backend/version, native Windows support, chat template/tool parser, context/KV/recurrent state, hardware and methodology, evidence class, verification status and outstanding checks. For community reports recover original links first. 
