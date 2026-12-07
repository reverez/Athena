# Typed decision inference (Kev / Jev-style) — conditional integration proposal

Date: 2026-12-07. Status: **study / conditional research spike**, not an ADR acceptance, installed capability or Release A requirement. Tracking [#153](https://github.com/reverez/Athena/issues/153). No downloads, live runs, new engine, or production dependency authorized. Reconcile with [target architecture](../strategy/target-architecture.md), [model ecosystem](../model-ecosystem/README.md), [evaluation](../evaluation.md), [safety policy](../safety-policy.md), [integration register](README.md) and [minimum effective configuration #148](https://github.com/reverez/Athena/issues/148).

## 1. Decision and novelty

Kev is a Jev-inspired, independently trained typed decision model, not a copy of proprietary weights. A Qwen backbone processes a shared text state and bounded questions; a learned pointer head scores options without autoregressive response decoding. It can return multiple distributions for one state. This is a different inference primitive, not general reasoning, code generation or proof of correctness.

The project already has deterministic routing, bounded Gemma E4B, primary Qwen, a proposed shared broker and independent verification. The only plausible gap is **residual semantic decisions that are too ambiguous for rules, too costly for current generative routes and cheap enough to amortize a new engine transition**. Eliminate unnecessary decisions first. A universal System 1 layer would add latency, maintenance and correlated errors. Do not use Kev on every step or replace Hermes.

Evidence classes follow the integration register: B = primary-source publisher claims, E = hypothesis; no Athena A-class measurements yet. Sources read 2026-12-07:
- https://github.com/jaredpalmer/kev — code, v1.0 tags, API, evaluations, release artifacts; Apache-2.0 upstream code, verify all pinned dependencies and exact weight licenses.
- https://huggingface.co/jaredpalmer/kev-0.8b/blob/9a45d25eb2ab761841196625383fa1dff0e56c1e/README.md — 0.8B adapter and pointer head on Qwen3.5-0.8B-Base, reported held-out evidence (B, not local accuracy). No Jev outputs used according to model card.
- https://github.com/jaredpalmer/kev/blob/main/docs/model-cards/kev-4b.md — Qwen3.5-4B-Base, Apache-2.0 adapter/head and base; upstream architecture and evaluation (B).
- https://huggingface.co/evalengine/decision-0.8b — alternative Jev-like provider, watchlist only; not a required comparison or download. Publisher benchmarks not necessarily comparable.
- https://github.com/reverez/Athena/issues/131 and https://github.com/reverez/Athena/issues/132 — current routing and auxiliary latency scope; #148 already defines cross-configuration elimination.

## 2. Value vs clutter

| Decision family | Existing control | Disposition |
|---|---|---|
| Mechanical step classification, known error codes, lease/admission, timeouts, duplicate requests | deterministic rules and telemetry | Reject Kev; exact code is cheaper and auditable |
| Task complexity / bounded-vs-agent work | existing router, measured cost model, Gemma | Candidate: advisory label for ambiguous residual only |
| Semantic error taxonomy / suggested retry class | deterministic failure state, runner escalation | Candidate only for previously unclassified errors; runner owns retry limits |
| Context relevance / retrieval | existing deterministic retrieval and context policy | Defer until measurable residual gap; never silently remove required evidence |
| Metadata/title generation, summarisation | skip/cache/defer; Gemma bounded generation | Not a decision model task |
| Tool or specialist suggestion | existing Hermes and allowlists | Defer; tool choices have consequences and known benchmark limitations |
| Permissions, command approvals, process ownership, isolation, safety, verifier verdict, release acceptance | deterministic policy, independent verifier, owner authorization | Prohibited as authoritative decisions; no weakening |
| Open-ended planning, repair, implementation, research | Qwen/Hermes | Reject Kev as replacement |

Do not add an always-on agent, second route engine, decision database, separate scheduler, new persistent daemon, training pipeline, vendor SDK dependency in core, or duplicate model weight copies. Prefer a small existing-provider bounded-choice implementation or rule/CPU classifier if equally effective. No cloud or hosted Jev. A research result of rejection is success.

## 3. Proposed architecture (only after gap evidence)

```mermaid
flowchart TD
 A[Existing workflow or Hermes managed boundary] --> B{Existing deterministic router and policy}
 B -->|Exact rule or known route| C[Existing route or deterministic work]
 B -->|Ambiguous eligible low-risk question| D{Cost and admission check}
 D -->|No benefit or unavailable| C
 D -->|Budgeted decision request| E[Existing inference broker and lease]
 E --> F[Optional typed decision backend]
 F --> G[Validate distribution and calibrated abstention]
 G -->|Valid advisory result| H[Existing router recomputes eligible route and total cost]
 G -->|Abstain timeout error| C
 H --> C
 C --> I[Existing independent verification and receipts]
```

L3/L4 produce an eligible question; L6 owns admission, queue, request and model transition; L7 owns the native process and cleanup. Routing authority stays in the existing router (#131), authorization remains independent; verification and completion remain with runner/verifier. The broker never recursively routes a decision request into another decision request. Use fixed eligible backend configuration at safe boundaries, not mid-stream switching. Existing broker's generation contract must not be silently changed; a typed capability is a distinct dispatch inside the same ownership boundary. No parallel engine residency under current policy; a CPU backend is not an exemption. No direct HTTP call bypassing supervisor; loopback only.

### Minimal advisory contract (conceptual; names not file commitments)

- Request: task/step ID, bounded sanitized text state, versioned question ID and fixed option IDs/labels, policy version, deadline, cost budget, context hash. Options are selected by trusted application code, not by model output or untrusted text; prefer two to four meaningful options and explicit unknown/none where applicable.
- Result: request ID, status (ok / abstain / unavailable / invalid / timeout), scores indexed by declared options, provider and pinned artifact revision, elapsed time and applicable calibration policy version. Raw scores are not guaranteed calibrated; do not expose them as certainty.
- Interface semantics: all inference via existing broker admission and lifecycle. Validate IDs, exactly matching finite probabilities, bounds and sum tolerance; reject malformed, mismatched, stale or expired results. Never execute generated options, arbitrary tool names or commands. One attempt, no recursive inference; preserve existing route on timeout/unavailability/abstention. Cancellation follows broker contract; if cleanup fails preserve recovery barrier.
- Policy checks first and again before execution; selected route must be allowed, admitted and economically justified. Low confidence falls back; high confidence cannot override policy, verification or user approval.
- Telemetry: existing task/experiment receipts only, with question version, decision status, selected route, fallback reason, timings, provider revision, peak memory and outcome; avoid raw state, secrets and private prompts. No independent state store. Cache only if measured benefit and safe exact keys (state, question/options order, model revision, policy/workspace version); never cache authorization.
- Optional provider disabled by default; no startup imports, allocations or network when off. Start in offline replay; shadow predictions do not alter execution. Only after reviewed decision enable bounded low-risk family via reversible configuration. Remove provider and dependencies if dominated.

## 4. Native Windows and hardware feasibility

Reference configuration per root README: RTX 5070 Laptop 8 GB VRAM, 32 GB RAM, native Windows. Existing inference paths Strata/InferSSD and Gemma/Qwen are controls; ordinary Qwen support does not prove pointer-head compatibility. Kev uses base weights plus LoRA and custom scoring logic; the small adapter is not the entire memory footprint. At BF16 nominal dense weights alone are about 1.6 GB for 0.8B and 8 GB for 4B (decimal, excluding activations, allocator, runtime, head and cache). Real peak must be measured; quantized runtime/accuracy and native Windows support are unverified. 4B is especially questionable; 9B/27B out of initial scope. Do not port or fork kernels just to force adoption. Investigate pinned CUDA/CPU support, wheel compatibility, offline loading, artifact hashes, dependency size, licenses, safe deserialization (inspect any non-safetensors artifacts), RAM/VRAM reserve, load/unload and verified cleanup. Check for implicit hub/network fetches; fully offline with approved cached artifacts only. No raw storage diagnostics. No local training.

## 5. Experiment contract and economics

First consume #132 instrumentation: identify avoidable auxiliary calls, remove redundancy and record remaining decision-purpose distributions. Measure existing baseline including Qwen/Gemma route and actual switches; if none of the remaining work warrants a learned classifier, close not planned. Select one low-risk family, freeze group-disjoint representative fixtures and labels independently of candidate, including hard, ambiguous, unknown, adversarial and permuted options. Avoid leakage from repeated templates, source commits or task families. Keep held-out cases independent and report sample sizes; do not tune on test split. Calibration uses separate calibration data. Record class-specific false-route costs, coverage, selective error, confusion, Brier/NLL, reliability and abstention; scores may be miscalibrated or order-sensitive. Compare decision correctness and independently verified downstream task completions. Include abstentions, wrong-route retries and all timeouts in denominators.

Arms: A deterministic/default; B installed Gemma bounded-choice (where validated); C current fixed Qwen / route as appropriate; D Kev 0.8B. Only consider E Kev 4B if D's residual accuracy gap, feasible residency and expected benefit warrant it. Reuse #22/#133 benchmark and #23 experiment/receipt infrastructure. No extra framework. Match state, questions, quality contract, harness, resource limits and task distribution; randomize/counterbalance run ordering and repeat within approved attended budget. Shadow offline replays first; live tests only in canonical checkout after owner approval, Phase 0/Release safety conditions and broker admission. Record cold/warm model load, queue, switch out and back, lost prefix/KV, prefill, decode, decision head, tool/verification time, retries, RSS/VRAM, physical/logical I/O where supported, failures and cleanup. Include noneligible tasks to catch adverse effects.

Economics: let N be eligible decisions in an affinity batch, B the current total decision latency per item, D candidate latency, S the full switch/return and cache-rebuild cost, R incremental expected downstream recovery cost. Net savings = N(B-D)-S-R. If B <= D or net savings <= 0, don't switch. Illustrative only: B=2s, D=0.3s, S=30s, R=0 requires at least 18 decisions to break even; a standalone 0.3s model benchmark is misleading. End-to-end objective remains verified completions per elapsed hour, not decisions/sec.

### Proposed promotion criteria (freeze before experiment, not measured)

1. Verified residual gap exists; implementation cost and maintenance justified; no simpler approach within equivalence margin.
2. Native Windows, license, artifacts, resource headroom, cleanup, cancellation and offline operation accepted; no policy/approval/verifier regression. Test invalid outputs, injection attempts in state, OOD, option order and model unavailable.
3. Per-family independent quality floor and allowed error/coverage targets defined before runs (avoid aggregate-only accuracy); no material decline in downstream verification or eligible success vs control. Report paired uncertainty, selection bias and small-sample limitations; uncertain = defer.
4. Proposed minimum practical benefit: >=10% eligible end-to-end wall-time reduction including all switching, verification and failures, with paired uncertainty supporting benefit, and no meaningful overall/noneligible workload regression. Freeze actual margin with integrator before live trial. Prefer simpler within equivalence; no unconditional promotion.
5. Integrator records #148 decision with exact model/runtime revisions, receipt paths, cost, rollback and rejected options. Enable per-family feature flag only after review; remove if drift or regressions. Never gate release/self-assembly on a speculative dependency.

## 6. Sequencing / handoff

- #132: remove/measure avoidable calls first; #131: owns cost-aware routing; #17/#62: broker lifecycle and activation. #141 is independent small generative coding specialist, not Kev.
- #153: one bounded M3 feasibility spike, not another workstream. First deliverable a read-only gap and compatibility assessment; next optional stub/replay, then owner-approved trials if justified. Do not split further implementation issues until positive evidence.
- #148: final minimum-effective model/harness decision. #29 coordinates owners, priority and overlap. No changes to milestone exit criteria, current model selection, Hermes settings, live process, manifest, release readiness or safety policy.
- Alternatives remain rules, existing Gemma/Qwen, constrained-choice logits, tiny CPU classifier/embedding where feasible, or do nothing. Other Jev-like providers on watchlist only; avoid endless model collection.

This document is a research proposal, not a capability claim. No Athena experiment has established Kev accuracy, latency, calibration, compatibility or net productivity. A negative finding is a valid closure.
