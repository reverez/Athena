# GPT-OSS-20B compatibility (WP-13, read-only)

2026-12-06. Issue [#18](https://github.com/reverez/Athena/issues/18) (read-only sub-scope); backlog
[WP-13](../strategy/backlog.md). **Research only: no download, no engine launch, no inference.** This document
does not authorise a download or a trial; both need the owner's explicit approval and one attended lease from the
canonical checkout only after applicable Phase 0 and Release A acceptance gates, including the explicit execution-boundary decision.

Evidence levels: **A** local run receipt, **B** local binary/source read or upstream source at the installed
revision, **C** publisher or third-party documentation, **D** derived estimate (arithmetic from A–C, not measured).

## Verdict

**The installed llama.cpp build contains implementation evidence for GPT-OSS; no installed Hermes-Lab launch path has been verified to load or serve it.**

| Question | Answer | Level |
|---|---|---|
| Does the bundled engine code implement gpt-oss? | Yes: architecture, MXFP4 (CPU and CUDA), attention sinks, sliding window and the GPT-OSS Harmony chat parser are all in InferSSD 261203.454's llama.cpp | B |
| Does `inferssd serve` (Hermes-Lab's launch path) accept it? | **Probably not.** The launcher refuses any MoE GGUF whose architecture has no InferSSD profile; gpt-oss has none | B (upstream source at the installed revision), not run |
| Does Strata 0.2.24 accept it? | **No.** Only `qwen4exp`/`qwen35moe` (plus Hy/Inkling) are installable; other architectures are `unsupported_architecture` | B |
| Would Harmony tool calls reach Hermes as OpenAI `tool_calls`? | Very likely, through the server's GPT-OSS parser; Hermes replays `reasoning_content` on local routes | B; Qwen3.6 tool-call observation reported by the prior operator, not independently rechecked |
| Does it fit AC-Laptop without SSD expert streaming? | Very likely: 11.28 GiB file, about 2 GiB dense plus about 10 GB experts, split across 8 GiB VRAM and RAM | C + D |
| Worth a download? | **Yes, conditionally**: one attended trial after Phase 0, *and* after an ADR for a native-graph launch path (below) | judgement |

## 1. Model facts (publisher, C)

`openai/gpt-oss-20b` `config.json` and model card, retrieved 2026-12-06:

- Apache-2.0. 21B total / 3.6B active parameters. `GptOssForCausalLM`, `model_type: gpt_oss`.
- 24 layers, hidden 2880, 64 query heads, 8 KV heads, head dim 64.
- 32 experts, top-4 routing, expert intermediate 2880.
- Vocabulary 201,088. Context 131,072, using YaRN ×32 from 4,096, `rope_theta` 150,000.
- Attention alternates sliding window (128 tokens) and full attention, 12 layers each. Learned attention sinks.
- MoE weights are MXFP4. Attention, router, embeddings and `lm_head` are not converted.
- The card claims it runs "within 16GB of memory".
- **Harmony only:** the card says the model "will not work correctly otherwise". Reasoning effort is low, medium or high, set in the system prompt.
- Published quality reference already in the [strategy README](../strategy/README.md): SWE-bench Verified 53.2, against 73.4 for Qwen3.6-35B-A3B. The publishers used different harnesses, and neither figure has been measured on this machine.

**Pinned file candidates** (HF API, retrieved 2026-12-06; nothing downloaded):

| Repo @ revision | File | Bytes | sha256 |
|---|---|---|---|
| `ggml-org/gpt-oss-20b-GGUF` @ `41e8a94d15d62070b36cf4553a0250717ecf46b8` | `gpt-oss-20b-MXFP4.gguf` | 12,109,566,624 | `27cd6c432c7672cb812a92f611cf3ba7bbc35928262bb1e1253ff4ee6ae35901` |
| `unsloth/gpt-oss-20b-GGUF` @ `d449b42d93e1c2c7bda5312f5c25c8fb91dfa9b4` | `gpt-oss-20b-Q4_K_M.gguf` | 11,624,759,488 | `c27536640e410032865dc68781d80a08b98f8db5e93575919af8ccc0568aeb4f` |

**Recommendation: use the ggml-org MXFP4 file.** It keeps the publisher's native MXFP4 experts and is the file llama.cpp's own guide uses. The other quantizations save less than 0.6 GB, because the experts are already 4.25-bit.

## 2. Installed engines (local read, B)

### InferSSD 261203.454 (`runtimes/inferssd-261203.454`, revision `9920c377`)

**The bundled llama.cpp contains architecture, quantisation and parser implementation evidence.** I extracted printable strings from the bundled binaries; nothing was executed. They show:

- `llama.dll`: the architecture name `gpt-oss`, the `blk.%d.attn_sinks` tensors, `%s.attention.sliding_window_pattern`, a `MXFP4 MoE` type, and the Harmony tokens `<|channel|>` and `<|call|>`.
- `ggml-base.dll` / `ggml-cuda.dll`: `dequantize_row_mxfp4` and `quantize_mxfp4`, CUDA `dequantize_block_mxfp4` and `quantize_mmq_mxfp4`, and `ggml_flash_attn_ext_add_sinks`.
- `llama-common.dll`: the specialised Harmony chat handler (`common_chat_params_init_gpt_oss`, the template `Using specialized template: GPT-OSS`, the analysis, commentary and final channels), and the presets `--gpt-oss-20b-default` and `ggml-org/gpt-oss-20b-GGUF`.
- `inferssd-server.exe` is a llama-server derivative:
  - It has `parse_tool_calls`, `reasoning_format`, `reasoning_content` and `chat_template_kwargs`.
  - It has the flags `--n-cpu-moe`, `--cpu-moe`, `--override-tensor`, `--no-mmap`, `--swa-full`, `--reasoning-format`, `--chat-template-kwargs` and `--no-jinja`.
  - `--no-jinja` exists and no standalone `--jinja` was found, which points to Jinja being on by default. The earlier Qwen3.6 canary author reported parsed tool calls although the launcher passed no Jinja flag (§3); the raw receipt is local-only.

**The launcher rejects models it classifies as routed-expert architectures if no profile exists.**
- Upstream `framework/src/inferssd/launch/typed.py` at the installed revision, function `_resolve` (B, read via GitHub, not run):
  - It takes the model's facts from the engine.
  - It looks the architecture up in `PROFILES` (`dsv`, `muse`, `kimi-k3`, `qwen4exp`, `qwen35moe`, `gemma4`).
  - If no profile exists and the model has routed experts, it raises `no model profile for the GGUF architecture …`.
- A dense model can run without a profile. GPT-OSS is MoE; how this exact build classifies the candidate GGUF has not been tested.
- `engine/src/ssd/model-adapter.cpp` `describe_experts()` has no gpt-oss case, so the SSD expert path would also refuse it ("this model architecture has no SSD expert support").
- No `serve` setting disables the expert path. The launcher also forbids passing `--n-cpu-moe`, `--override-tensor` or `--chat-template*` as extra arguments.
- `hermeslab/engine.py` `_gemma()` starts every InferSSD model as `inferssd.exe serve -m … --resources … --context … --prompt-cache-mib 64`. So the existing Hermes-Lab path is expected to hit this refusal if it classifies GPT-OSS as having routed experts; neither classification nor launch was exercised.

**Unverified:** whether the engine reports gpt-oss's expert tensors as routed experts. This decides between refusal and a plain native load. It is very likely, because the llama.cpp gpt-oss graph uses separate `ffn_{gate,up,down}_exps` tensors. It can be confirmed offline after a download with `scripts/Inspect-LabGGUF.py`, before any launch.

### Strata 0.2.24 (`runtimes/strata-0.2.24`)

- `control/strata_control/feed.py`: `MODEL_FAMILIES_INSTALLABLE = ("qwen4exp", "qwen35moe")`.
- `models.py` marks any other architecture `unsupported_architecture`, with the message "add it as a Custom model API with llama-server instead".
- `strata.exe` contains MXFP4 kernels and `attn_sinks` strings. These are shared code; there is no gpt-oss engine path. Only the GGUF converter (`third_party/strata-gguf-py/.../gpt_oss.py`) knows the model.
- **Not supported.**

## 3. Harmony through Hermes (B, partly A)

The path is Hermes `custom` provider → `chat_completions` → `http://127.0.0.1:<port>/v1` (`config/hermes-home/config.yaml`) → llama-server Jinja template → model.

1. **Rendering and parsing happen in the server.** The GGUF's embedded Harmony template and llama.cpp's GPT-OSS parser turn:
   - the `commentary to=functions.<name>` channel into OpenAI `tool_calls`;
   - the `analysis` channel into `reasoning_content`;
   - the `final` channel into `content`.

   Hermes never sees Harmony tokens if parsing succeeds.
2. **Earlier Qwen3.6 canary: reported local observation, not independently verified in this review.** The original [WP-13 report (#35)](https://github.com/reverez/Athena/pull/35) cites the owner's canonical checkout receipt `experiments/qwen36-canary-20261205-191730/canary.json` (local-only, not tracked). Its author reported two parsed tool calls on P4 (Hermes) and a P3 text answer without a tool call. This does not independently establish parser correctness. The distinct [6 December P0-8 canary record](https://github.com/reverez/Athena/issues/10#issuecomment-7457734395) reports an operational pass but a model-negative P3, with Hermes skipped; it cannot verify the earlier P4. Neither run establishes GPT-OSS compatibility.
3. **Reasoning is replayed.** In the Hermes install under `config/hermes-home/installs/…/agent/message_sanitization.py`, `route_reasoning_carriers()` classifies a loopback `custom` endpoint as a local server, and `_LOCAL_CARRIERS = {reasoning_content, reasoning}`. So assistant tool-call turns keep `reasoning_content`, which the gpt-oss template expects on multi-turn tool use.
4. **Reasoning effort:** set it with `--chat-template-kwargs '{"reasoning_effort":"low|medium|high"}'`. The flag is present (B). Start with `low` or `medium` for latency.

**Risks:**
- If the parser fails on malformed Harmony, raw `<|channel|>` text reaches `content`. Hermes neutralises Harmony tokens only in its Codex Responses adapter, not in `chat_completions`.
- Community reports note gpt-oss needs native tool calls and handles prompt-based tool formats poorly. Hermes uses native `tools`, so this should be fine.
- Do not set a repetition penalty (llama.cpp guide, C).

## 4. Resource fit on AC-Laptop

The machine has 31.4 GiB RAM, an RTX 5070 Laptop GPU with 8 GiB, and NVMe (`config/hardware.json`).

Derived estimate (D):
- **Experts:** 24 layers × 32 experts × 3 × 2880² weights is about 19.1B parameters. At 4.25 bits that is about 10.2 GB, about 0.42 GB per layer.
- **Dense part:** the rest of the file, about 1.9 GB (attention, router, embeddings and `lm_head` in BF16/F16).
- **KV cache:** full-attention layers take 12 × 2 × 8 × 64 × 2 B = **24 KiB per token** at F16. The sliding-window layers hold a fixed ~3 MiB (128 tokens). At 32K context that is about 0.75 GiB.
- This matches llama.cpp's published 0.2 GB of KV per 8,192 tokens (C).
- **Placement:** dense weights, KV and about 2–2.5 GB of compute buffers on the GPU leave room for roughly 5–8 layers of experts in VRAM. Illustratively, `--n-cpu-moe` might be about 16–19, putting about 7–8 GiB of experts in host RAM; placement and buffers must be measured. llama.cpp's guide gives 16–22 for 8 GB GPUs (C).
- **Estimated total host need:** about 9–11 GiB, not a measured peak or admission verdict. Apply the actual current supervisor/admission rules (including reserve and overhead) to a future approved run.
- **Comparison:** Qwen3.6-35B-A3B on InferSSD streams about 19.7 GB of experts from SSD. The earlier canary author reported **3.6 tokens/s prefill and 6.1 tokens/s decode** on a 27-token prompt (local-only 5 December receipt cited in §3, not independently rechecked). Treat these as reported historical observations, not verified comparison data or a prediction.
- Proposed native in-memory placement aims to keep every expert in RAM or VRAM; actual residency and page faults remain unmeasured. Its active parameters are 3.6B against 3B, but each token touches far fewer bytes. **Hypothesis, not evidence:** prefill and decode should be several times faster. That is the latency case for the trial.
- **Memory mapping:** with mmap (the default), experts are file-backed pages and may be re-read under memory pressure. `--no-mmap` makes them resident and visible to the resource supervisor's commit accounting. The trial should record both choices explicitly.

## 5. What a trial needs (proposal, not implemented)

**Launch path decision (ADR needed, Runtime and owner).** There are three options:
- (a) A native-graph engine kind. The engine is the raw `inferssd-server.exe -m <gguf> --host 127.0.0.1 --port <p> -c 32768 --n-cpu-moe <n> -ub 2048 -b 2048 --chat-template-kwargs '{"reasoning_effort":"medium"}'`, launched by Hermes-Lab instead of through `inferssd serve`.
  - `inferssd-server.exe` is already in `hermeslab/engine.py` `ENGINE_NAMES`, so `engines_running()`, ownership checks and stop verification already cover it.
  - Lease, supervisor, admission and cleanup stay unchanged.
- (b) An upstream InferSSD feature: a gpt-oss profile, or a `serve` option for native in-memory experts.
- (c) Reject the model.

**Candidate recommendation: (a), subject to ADR and safety review.** It may reuse the bundled llama.cpp without a new runtime download. The illustrative command is not a direct-launch instruction or authorization; the adapter must preserve the lease, admission, supervision, cleanup, receipt and recovery contracts.

**Smallest proposed live test** (only after applicable Phase 0/Release A gates and separate owner approval, attended, canonical checkout, one lease):
1. Download the pinned ggml-org MXFP4 file above, after explicit approval of that file and size. Verify its sha256.
2. Offline: `Inspect-LabGGUF.py` to confirm the architecture, expert tensors and embedded template.
3. One canary through the existing safety layer (`supervised_run`), `--skip-hermes` first:
   - probes P1 models, P2 chat, P3 tool call;
   - then P4 Hermes;
   - then a matched short prefill sweep with pinned prompt hashes (#18 acceptance 1);
   - record admission, `--n-cpu-moe`, mmap choice, ms/token, peak commit, I/O and cleanup evidence.
4. Stop rule: any cleanup, barrier or supervisor-abort problem ends the trial. A model-negative result is recorded, not retried.

**Experiments-side work this needs** (my scope, after the ADR):
- a `NativeServerEngine` adapter, a subclass like `Invoke-Qwen36Canary.InferSSDEngine`;
- a gpt-oss canary variant reusing the existing probes.

`hermeslab/registry.py` and session wiring stay with Runtime and come only after the trial shows feasible latency (#18 acceptance 2).

## 6. Open items before any download

- Confirm that the engine treats the gpt-oss GGUF as routed-expert (decides whether `serve` refuses). This needs the file. It is an offline GGUF header read.
- Confirm the raw server's `--help`/defaults (Jinja on, `--n-cpu-moe` accepted). Running the binary even with `--help` is left to the attended session.
- The ADR for the native-graph launch path (§5).
- Applicable Phase 0/Release A gates and explicit owner approval of the download (12.1 GB) and trial, separately.

## Sources (retrieved 2026-12-06)

- `https://huggingface.co/openai/gpt-oss-20b` (card), `…/raw/main/config.json`.
- `https://huggingface.co/api/models/ggml-org/gpt-oss-20b-GGUF?blobs=true`, `https://huggingface.co/api/models/unsloth/gpt-oss-20b-GGUF?blobs=true`.
- `https://github.com/wici-ai/inferssd` at `9920c37749a793a56d826ca51c0f982f0aa4600e`:
  - `README.md`, `docs/model-compatibility.md`;
  - `framework/src/inferssd/launch/typed.py`, `engine/src/ssd/model-adapter.cpp`.
- `https://github.com/ggml-org/llama.cpp/discussions/15396` (gpt-oss guide; the page was truncated when read, so later comments are summarised, not quoted).
- Local: the InferSSD and Strata runtime files above, the Hermes install under `config/hermes-home/installs/`, `config/hardware.json`, and the canary receipt above.
