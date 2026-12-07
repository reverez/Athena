# Minimum effective intelligence: research and selection protocol

2026-12-07 | Proposed research synthesis; implementation/selection gate [#148](https://github.com/reverez/Athena/issues/148). Not an ADR, new framework, new milestone, runtime change, or authorization to download or run inference. The [foundation-first queue](https://github.com/reverez/Athena/issues/29), existing architecture/ADRs, and safety gates govern. This consolidates the Millie/LLMs For All investigation, broader model screening and minimal-agent literature; it narrows rather than expands the production architecture.

## 1. Decision principle

Select the smallest **measured** non-dominated configuration maximizing verified work per elapsed machine-hour on AC-Laptop (Windows native, RTX 5070 Laptop 8 GB VRAM, 32 GB RAM). A model is a candidate, not a component. A paper is a hypothesis source, not a dependency. A large model is not inherently better at work/hour; a cascade is not inherently faster. Use one authoritative Athena task state, Hermes for general agent execution, existing deterministic workflow, registry/router/broker/lease/supervisor and verifier. No cloud inference, local training, expert pruning, duplicate executive/engine manager or simultaneous engines. Do not change permissions or resource policy to improve metrics.

Default hypothesis: one qualified everyday model; keep the installed large control and fast specialist until evidence establishes whether an escalation or specialist adds marginal value. Compare one-model deployment first, then default+escalation; a third model or alternate backend needs demonstrated residual gap and independent review. Preserve fixed-model controls and rollback. Do not commit to permanent tiers.

## 2. Source register and evidence

Use the model ecosystem A–E taxonomy in [candidates.md](candidates.md) and architecture optimisation taxonomy in [research README](../research/architecture-optimisation/README.md) in their respective contexts; do not conflate the letter codes. Below, primary-source method, publisher result and engineering hypothesis are spelled out. No new local measurement was made. Publisher benchmark results across models/harnesses/quantizations are screening signals, not a leaderboard.

| Primary source | Finding / relevance | Decision |
|---|---|---|
| [AI Agents That Matter](https://arxiv.org/abs/2407.01502) (2024; abstract rechecked) | Joint cost/accuracy optimization, holdout and reproducibility failures; cost savings in authors' setting | Pareto selection, frozen task sets, per-class reports; no new system |
| [Agentless](https://arxiv.org/abs/2407.01489) (2024; abstract rechecked) | Localize, repair, validate without letting LLM choose each next action; 32% SWE-bench Lite in original evaluation | Existing deterministic workflow and test oracle; no second executive |
| [mini-SWE-agent](https://github.com/swe-agent/mini-swe-agent) | Minimal shell-agent reference; use identical model and verifier to isolate harness overhead | Benchmark pattern only under #15/#133; do not install as permanent executive |
| [The Complexity Trap](https://arxiv.org/abs/2508.21433) (2025; abstract rechecked) | Observation masking roughly halved inference cost vs unrestricted history, competitive with LLM summaries in authors' SWE-agent experiments | Compare deterministic bounded observation masking with current context handling; retain original logs and protect prefix reuse |
| [PatchPilot](https://proceedings.mlr.press/v267/li25cf.html) | Structured repair and validation | Reference only; reuse existing Factory and verifier |
| [FrugalGPT](https://arxiv.org/abs/2305.05176), [RouteLLM](https://arxiv.org/abs/2406.18665), [routing/cascading](https://arxiv.org/abs/2410.10347) | Cost-aware model selection and escalation | Adapt principles to elapsed local time; no routing service or trained router by default |
| [Optimal test-time compute](https://arxiv.org/abs/2408.03314) | Adaptive compute on reasoning tasks | Fixed task budgets first, conditional additional computation; no transfer of reported multipliers to laptop |
| [Scaling agent systems](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/), [Building effective agents](https://www.anthropic.com/research/building-effective-agents) | Task structure and orchestration complexity matter | Optional delegation only; no default planner/critic/supervisor chain |
| [METR time horizons](https://metr.org/time-horizons/), [SWE-bench Pro](https://arxiv.org/abs/2509.16941) | Human-calibrated task difficulty and more challenging engineering evaluation | Use original task packs and separate capability classes; not parity claims |
| [Timeout Cascades](https://arxiv.org/abs/2611.24324), [agentic token consumption lead](https://arxiv.org/abs/2604.22750) | Prior discussion flagged cascade wall-time tradeoffs and variability in generation length | Leads only; source/quantitative claims not reverified in this documentation pass. No numerical adoption claim |

For sources not explicitly marked rechecked, verify revision, methodology and claims before quoting quantitative results. The upstream studies do not establish a winning Athena architecture.

## 3. Millie / LLMs For All — selective reuse, not adoption

Primary sources: [Millie 2 paper v2](https://arxiv.org/abs/2611.41874v2) (abstract rechecked: 177B model, authors report 14.1 t/s short and 9.9 t/s at million-token context on a 12 GB phone; not Windows results); [runtime](https://github.com/llmsforall/millie-runtime), [runtime guide](https://github.com/llmsforall/millie-runtime/tree/main/tools/millie2), [releases](https://github.com/llmsforall/millie-runtime/releases), [CLI](https://github.com/llmsforall/millie-cli), [local lifecycle](https://github.com/llmsforall/millie-cli/blob/main/docs/local-model-startup.md), [repetition](https://github.com/llmsforall/millie-cli/blob/main/codex-rs/core/src/repetition.rs), [pathology](https://github.com/llmsforall/millie-cli/blob/main/codex-rs/core/src/pathology.rs), [tensor formats](https://github.com/llmsforall/millie-runtime/blob/main/docs/tensor-types.md), [hot experts](https://github.com/llmsforall/millie-runtime/blob/main/docs/hot-experts.md).

Organisation technical articles: [Millie 1 coding](https://github.com/llmsforall/llmsforall.github.io/blob/main/blog/millie-cli/index.html), [Millie 1.1](https://github.com/llmsforall/llmsforall.github.io/blob/main/blog/millie-1-1/index.html), [Millie 2](https://github.com/llmsforall/llmsforall.github.io/blob/main/blog/millie-2/index.html). Earlier [AutoGRAMS](https://github.com/autograms/autograms) is an independent founder-related research reference, not a required component.

| Technique | Reconciliation with Athena | Disposition |
|---|---|---|
| Predictive expert loading and residency | Existing Strata/InferSSD and #19/#20; first distinguish exact-route prefetch from changed expert choice | Compare existing upstream implementations; no custom kernels |
| Residency-biased expert selection | Changes routing semantics, even with complete weights | Not approved under no-pruning/exact-expert policy; explicit owner decision required before any such experiment |
| Residency-biased attention | Platform/model specific; no immediate million-token workload requirement | Research only; measure real context need under #21 |
| MTP/speculation, persistent prefix | Existing cache/speculation research #19; cache identity must include model, quant, tokenizer, template, runtime/config and exact prefix | Reuse current engine flags before new backend; count cache invalidations and switching |
| Low-bit trained scales | Published weights can be used without local training; custom tensor support may be needed | Reuse qualified artifacts only; no new quantization/training pipeline |
| Streaming repetition, repeated calls, bounded recovery | #132/#131/#137; compare existing guards; chunk count is not necessarily token count | Offline replay first; false-positive tests on legitimate repetitive code; cancel safely, do not execute incomplete tools or replay side effects |
| Model ownership and attach/cleanup | Existing #17/#62/#136 and lease/supervisor | Audit against existing contracts; no new manager |
| Millie CLI / AutoGRAMS | Hermes and durable workflows already present | No second executive, no runtime dependency; optional comparison only if current worker demonstrably bottlenecks |

Millie 1/1.1 and 2 Flash Preview are intermediate candidate families; 2 Q3/Ternary are large streamed challengers. Flash Preview is a different early Qwen 4-derived checkpoint according to the runtime release notes, not a 177B compression; recheck exact model card, embeddings, shards and routing before acquisition. Windows packaging does not establish native GPU performance, and Apple streamed attention results do not transfer to the Windows backend. Prior CLI packages targeted macOS/Linux. Keep these as research references unless a matched local trial wins.

## 4. Model candidate screen (delta to existing registry, not a second registry)

Existing [candidate registry](candidates.md), [experiment plan](experiment-plan.md) and #18/#141 remain authoritative for qualification. All additions below are **unqualified leads**, not a download list. Controls: installed Gemma E4B and Qwen3.8-Flash-Next. Preserve existing Qwen3.6 canary and its timeout evidence.

| Candidate / source | Hypothesis and order | Rejection / caution |
|---|---|---|
| [Strata Qwen4-35B-A3B](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata) | Existing-engine challenger; source card rechecked, requires Strata >=0.2.26; check compact first | Include n-gram embedding table, draft, cache, driver and OS reserve; verify exact build, full-expert policy, native tool parser, rollback; do not upgrade installed engine silently |
| [Qwen3.6-35B-A3B](https://huggingface.co/Qwen/Qwen3.6-35B-A3B), [GPT-OSS-20B](https://huggingface.co/openai/gpt-oss-20b) | Existing #18 candidates; exploit sunk setup before new downloads | Existing timeouts and compatibility evidence must not be erased |
| [Ternary Bonsai 2.5 27B](https://huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF) | Compact dense challenger, upstream Q2_0 usage and Windows instructions confirmed on card; test stock compatible build before custom fork | Exact Q2_0 artifact differs from smallest proprietary/custom packing; dense active compute, KV and runtime overhead may erase benefit; verify build/version/correctness |
| [MiMo V2.6 Distill Qwen 9B](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Distill-Qwen-9B) | #141 compact specialist vs Gemma and appropriate base comparator | Compare actual native quant tool/patch quality; no role if dominated |
| [Ornith 1.5 35B-A3B](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | Coding-focused MoE alternative under #18 | Source/revision/quant compatibility recheck before prioritization |
| [Millie Flash Preview](https://huggingface.co/llmsforall/Millie-2-Flash-Preview-2026-12-05), [Millie 1.1](https://huggingface.co/llmsforall/Millie-1.1-35B-A3B-Ternary) | Conditional compressed challengers if conventional supported engine fails efficiency target | Custom runtime/route semantics, complete weights, tool compatibility, exact license and Windows evidence required |
| [Millie 2 Q3](https://huggingface.co/llmsforall/Millie-2-Q3), [Ternary](https://huggingface.co/llmsforall/Millie-2-Ternary) | Defer large streamed comparison until deep-tier marginal value proven | Same-model parent comparison first; expensive storage/compute; routing constraint |
| [ISTA-DASLab Qwen4 GGUF](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF) | Quantization comparator if fit and standard engine support | Include separate embedding storage; avoid redundant downloads |
| Existing LFM3, LFM2.5, Gemma26, Qwen3-Coder, other registry leads | Only if uncovered workload gap justifies a trial | Do not add a model to perform deterministic classification or enforce permissions |

Before every trial, capture publisher and quant repo/revision, licenses, files and hashes, complete storage and estimated peak host/device working set, actual engine/build and tensor/embedding support, tool template/parser, local context and cancellation, routing policy, approved disk reserve and fallback. Candidate order is conditional on compatibility and the already-installed controls; no more than one new candidate acquisition at a time. Search widely, screen offline, benchmark a small shortlist, stop when no credible marginal improvement remains.

## 5. Experimental design: reuse RIEF and #23

Freeze original unseen tasks and independent verifier outside writable candidate workspace; separate tuning and final holdout. Include simple greenfield, bounded repair, multi-file work, hard debugging/reasoning and actual research/document tasks. Do not optimize for the calculator alone. Predefine per-class quality floor, maximum time/token budget, safety and resource gate, equivalence margin and meaningful speed gain before seeing results. Use paired tasks, repeated trials, fixed fixtures/model revisions and counterbalanced run order to reduce thermal/cache bias; record seeds and cold/warm state. Small pilots are screening, not statistically robust claims. Report counts and uncertainty (paired bootstrap or appropriate exact intervals, plus median and p95 only with adequate sample); retain failures/timeouts. Separate model, quant, backend and harness changes where feasible; if coupled, label comparison as a system-level bundle.

Primary metric: verified weighted work/hour = 3600 * sum(predeclared task weights * verifier pass) / sum(total elapsed seconds). Failed attempts consume denominator, no numerator; timeout and incomplete work not successes. Report per-class unweighted rates too. For concurrent ordinary processes use actual campaign wall time, not summed overlapping durations. Include startup, queue, prefill, generation, tool and approval, independent checks, repair, model switching/return and cleanup. Resource failures and unsafe actions fail the gate regardless of speed.

Routing for a loaded large model: expected small-first time = switch-to-small + small attempt + P(failure)*(switch-to-large + large recovery) + any required return-to-default cost. Compare with measured large-only time and success distribution; do not assume escalation always succeeds. Include cache loss, admission, uncertainty, batching and hysteresis; avoid per-tool switches. Prefer deterministic decision table and measured estimates over extra LLM router. Never permit an unverified model to make safety decisions.

### Paired configurations (incremental, not exhaustive factorial)

1. Current fixed large and installed fast bounded control; repeat historical workloads with clean fixture.
2. One qualified efficient default, fixed harness. Eliminate clearly dominated candidates after short screening, with adequate replication for borderline results.
3. Same winning default with optional stronger escalation; measure full switching/recovery and hard-task complementarity. Third model only if clear residual marginal value.
4. Hold model fixed for optional harness ablations: current vs deterministic observation masking (logs retained externally, retrieval by reference; preserve errors/invariants), unnecessary auxiliary calls, narrowed tools, minimal patch worker, optional planning/delegation. Measure token/turn savings vs verified outcome. Do not ablate safety, approval, isolation, process ownership or verifier.
5. Existing inference flags/cache/speculation ablation #19/#20 separately, same model/task/prompt; count physical vs logical I/O and actual cache hits.
6. Qualify finalists on holdout, attended endurance, and recovery. Select simpler configuration within predefined equivalence margin; no mandatory three-tier system.

## 6. Workstream ownership and non-adoption rules

| Issue | Additional evidence / scope (no new implementation lane) |
|---|---|
| [#18](https://github.com/reverez/Athena/issues/18) | Intermediate screening delta, standard upstream first, exact native build and candidate elimination |
| [#141](https://github.com/reverez/Athena/issues/141) | Compact candidates and matched fast-worker qualification, no extra role by default |
| [#131](https://github.com/reverez/Athena/issues/131) | Routing break-even, switch/return costs, fixed-model control, safe task boundaries |
| [#132](https://github.com/reverez/Athena/issues/132) / [#15](https://github.com/reverez/Athena/issues/15) | Existing guard audit, observation masking, minimal worker and delegation ablation |
| [#19](https://github.com/reverez/Athena/issues/19) / [#20](https://github.com/reverez/Athena/issues/20) | Existing cache/prefetch/speculation first; no runtime port |
| [#22](https://github.com/reverez/Athena/issues/22) / [#133](https://github.com/reverez/Athena/issues/133) / [#23](https://github.com/reverez/Athena/issues/23) | Frozen paired benchmark, ledger and verification, no duplicate benchmark framework |
| [#148](https://github.com/reverez/Athena/issues/148) | Final cross-configuration synthesis, explicit keep/reject/retire decision and rollback |

Every optional dependency must identify a demonstrated gap, alternatives already available, measured marginal utility, complexity/maintenance cost, failure/rollback behavior and rejection threshold. Reuse/replace before adding. No code, config, ADR, weights, live work or release promotion from this note. Owner/integrator reviews evidence and approves any future implementation or retirement. No new milestone; follow existing foundation-first order. Until then the actual best configuration is unknown.
