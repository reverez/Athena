# External solutions for verified local coding productivity

Date: 2026-12-07. Status: research and adoption proposals, not accepted ADRs, performance guarantees or permission to install/run. Complements calculator post-mortem PR #138 and existing optimization roadmap. Primary sources rechecked on date of note; no upstream code imported.

## Decision context

The completed interactive Hermes calculator took 1,462.5s, 4,525 primary output tokens and approximately 99.1% inference time; independent exploratory Tk widget checks passed 13/21 (not a standardized quality score). Main decode 1,183.757s (3.82 t/s). A better harness should reduce inference volume and verification errors; smaller models should avoid unnecessary expert streaming. Neither a large model nor an agent's declaration proves correctness. Optimize independently verified work per wall second, not model size or raw t/s.

Preserve native Windows, existing Athena runner/router, Hermes interactive capabilities, local-only inference, one authoritative live lease, resource supervisor, current release boundaries, no training, no simultaneous engines, owner approval for downloads and live runs.

## Source register and transfer decisions

| Source (primary publication or project) | Mechanism | Proposed adoption and limits | Issue |
|---|---|---|---|
| [Aider architect/editor experiment (2024)](https://github.com/Aider-AI/aider/blob/main/aider/website/_posts/2024-09-26-architect.md), [modes](https://aider.chat/docs/usage/modes.html), [repo map](https://aider.chat/docs/repomap.html), [commands](https://aider.chat/docs/usage/commands) | Separate solution planning from concrete edits; compact repo map; lint/test feedback | First reuse patterns: focused context, search/replace or bounded patch, validated apply. Compare optional Aider worker only if measurable. Hosted-model benchmark is not local speed/quality evidence; architect adds requests, skip for easy tasks. | #15 #131 #135 |
| [Agentless, Xia et al. (2024/2025)](https://arxiv.org/abs/2407.01489), [implementation](https://github.com/OpenAutoCoder/Agentless) | Structured localization, repair and validation without model selecting every next action | Reuse stages in existing runner, deterministic environment prep and test gates. Research targets repository repair; adapt, not assume greenfield transfer. Independent held-out checks still required. | #135 #137 |
| [SWE-agent, Yang et al. (2024)](https://arxiv.org/abs/2405.15793) | Agent-computer interface specialized for code browsing, editing and execution | Use bounded tools, compact outputs, structured diagnostic feedback. Compare identical model with different tool interface; no unrestricted shell promotion. | #15 #132 |
| [mini-SWE-agent](https://github.com/SWE-agent/mini-swe-agent) | Minimal loop and shell/action interface; upstream reports >74% SWE-bench Verified with its configurations | Reference comparison, not proof for small local models. Bash-centric implementation may conflict with native Windows and isolation; use offline compatibility assessment, do not install another executive. | #15 #133 |
| [FrugalGPT, Chen et al.](https://arxiv.org/abs/2305.05176) | Cost-quality model cascades | Replace API price with total local execution cost; choose cheap qualified route then escalate on bounded verification failure. Published cost figures do not transfer to local latency. | #131 |
| [RouteLLM, Ong et al.](https://arxiv.org/abs/2406.18665) | Strong/weak routing learned from preference data | Start deterministic routing with observed per-task success/cost; no training or extra LLM call for routine routing. Preference labels are not equivalent to software acceptance. | #131 |
| [SWE-agent-LM-7B](https://huggingface.co/SWE-bench/SWE-agent-LM-7B), [SWE-smith assets](https://swesmith.com/getting_started/assets/) | Qwen2.5-Coder-derived models specialized using software repair trajectories | Candidate for offline compatibility/license/quant audit, not a qualified model. Compare greenfield and repair separately, no training. | #141 |
| [Qwen3-Coder-30B-A3B](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct) | Sparse coding and function calling | Intermediate candidate only; 30B total, 3B active does not imply small resident weights. Coordinate with #18; do not duplicate current intermediate model work. | #18 |
| [llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md), [speculation](https://github.com/ggml-org/llama.cpp/blob/master/docs/speculative.md) | Prompt reuse/checkpoint controls, grammar-constrained output, speculative decoding | Evaluate supported engine/model versions, JSON schema and patch constraints, cache continuity across auxiliary requests. Schema validity is not semantic correctness. Current Strata/InferSSD remain baseline; no engine replacement absent measured benefit. | #132 #19 |
| [PowerInfer-2](https://arxiv.org/abs/2406.06282), [project](https://powerinfer.ai/v2/) | Storage-aware inference with fine-grained I/O/compute overlap | Research reference for profiling and prefetch/residency; smartphone hardware and sparsity differ from this Windows MoE. No implied code compatibility. | #19 #20 |
| [FlexGen](https://proceedings.mlr.press/v202/sheng23a.html) | GPU/CPU/disk placement for high-throughput generation | Defer direct integration; latency-insensitive batched workload differs from interactive single-slot tasks. Use placement ideas only. | #19 |
| [SWE-bench harness](https://www.swebench.com/SWE-bench/api/harness/), [grading implementation](https://github.com/SWE-bench/SWE-bench/blob/main/swebench/harness/grading.py) | Fail-to-pass and pass-to-pass evaluation, explicit grading evidence | Extend existing independent verification with frozen target/regression checks, distinguish infra failure and missing test results from passing. No need to import entire Docker-oriented benchmark. | #14 #137 |
| [pytest exit codes](https://www.pytest.org/en/latest/reference/exit-codes.html) | Deterministic execution status | Preserve test exit separately from cleanup; missing tests or failed receipts cannot satisfy acceptance. Use standard-library unittest if dependency not present; don't install for its own sake. | #137 #135 |
| [Microsoft Windows Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) | Owned process groups and lifecycle management; kill-on-close | Reuse ownership contract plus appropriate job handles and descendant checks. Job Objects do not enforce full filesystem/network isolation. No broad process-name kill. | #136 #11 |

Other model names (e.g. SWE-Next, SERA and OpenHands LM) and SSD-MoE research mentioned in brainstorming are secondary leads, not ranked or selected in this note until exact checkpoints, primary publications, licenses and engine compatibility are verified. Published benchmark scores are not directly comparable across models, prompts, quantizations, harnesses and task families. No reported external speedup is claimed for Athena.

## Proposed architecture (extend existing components)

1. Hermes remains the user-facing interactive path. Managed tasks use Athena's existing workflow/runner, not a second executive.
2. Deterministic inspection, template selection, task spec and acceptance contract first. Freeze independent checks before candidate work.
3. Router selects fastest quality-qualified admissible model at safe task boundary. Rule-based policy first; no model call to route routine steps. Evaluate actual model load, prefill, decode, verification and expected repair/escalation costs. Hard resource and safety constraints precede ranking.
4. Small generation/editor worker emits bounded file or validated patch; no native tool-call requirement for pure generation. Focus context with repo maps when useful; don't copy entire repository repeatedly. Larger architect invoked only for complex tasks.
5. Deterministic compile/lint and test checks, persistent receipts, owned execution and cleanup. Independent verifier is authority, not candidate text. Report actual failed/skipped/unknown checks; use bounded repair with compact diagnostics and escalate if unresolved.
6. Preserve durable task/result identity, exact candidate/receipt binding and recovery. Completion summary derived from evidence. Optional isolated subagents only for work with measured benefit, serial inference under existing lease.

Local cost objective: minimize expected verified completion time = load/switch + prefill + decode + tests + expected repair/escalation + cleanup; condition on task-specific independent quality floor, available memory, compatibility and permissions. Do not assume model size determines performance.

## Model qualification and memory

Start with installed Gemma E4B bounded generation (historical 57–62 t/s, quality and tool calling not established for this task). Candidate dense 7–8B 4-bit ideal weight-only arithmetic ≈3.26–3.73 GiB; actual file size, quant metadata, KV, activation buffers, display/driver reserve and other processes matter on ~8 GiB GPU/32 GB RAM laptop. Measure actual peak residency and performance. 30B/3B-active MoE still requires access to all relevant expert weights. #141 owns small specialist qualification; #18 owns intermediate options. No downloads without owner authorization. No new training.

## Matched experiments (design offline; live gates unchanged)

Do not confuse a different model plus a different harness with a model-only improvement. Freeze unseen greenfield GUI tasks AND repository repairs, independent acceptance, task/time budgets, versions, quantization, context, input hashes, seed/sampling where applicable, warm/cold state, and cleanup rules. Include negative/timeout results. Match repetitions, report medians/ranges and uncertainty; keep test source inaccessible to candidate as far as existing boundary permits, document residual same-user risks.

| Arm | Model | Execution | Contrast |
|---|---|---|---|
| A | Current Qwen | Direct Hermes | Observational reference, reproduce on matched fixture |
| B | Current Qwen | Managed deterministic workflow | A/B harness effect |
| C | Installed Gemma | Same bounded generation path as Qwen subset | Model effect within compatible workflow; do not require unverified native tools |
| D | Qualified small specialist | Same managed workflow | Model effect B/D where interfaces match |
| E | Same qualified specialist | Optional focused editor/minimal worker | D/E harness ablation, if supported |
| F | Qualified cascade | Managed workflow, bounded escalation | D/F escalation benefit |
| G | Same qualified model/workflow | Generic blueprint vs no blueprint | Isolate template contribution |

Record verified completions per wall hour, quality and regression checks, time to first valid file and final verified receipt, model/auxiliary call counts, tokens, cache reuse, prefill/decode, switching, retries, memory, I/O, ownership and cleanup. Compare independent acceptance before speed claims. Separate GUI function checks from human aesthetics rubric. Under 3 min for calculator-class verified work is target, under 1 min for supported templates is stretch; neither is established.

## Milestone integration and execution order

Use existing GitHub product milestones, not historic development M0–M6 labels or research phases. M1 Operational Alpha: #136/#137 P0 for unattended readiness; keep supervised release acceptance unchanged pending owner review. M2 Software Factory: #135, existing #13/#14/#15. M3 Efficient Intelligence: #131/#132/#133/#141 plus existing #17–#22. No new milestone necessary; track acceptance in linked issues.

Offline order: ownership and fail-closed gates first; blueprint, compact worker and fixture can be developed in claimed non-overlapping files; integrate routing and cache telemetry; independently qualify models and evaluate matched arms only with authorized attended lease. Existing coordination #29 governs ownership and workload limits. Source/version/license review precedes reuse of code. Do not imply research alone authorizes downloads, live slots, merges or changes to runtime.
