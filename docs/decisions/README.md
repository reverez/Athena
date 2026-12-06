# Architecture decision register

Accepted means a working baseline, not immutable architecture. See [templates](../templates/README.md). Add individual ADR files when a decision needs detailed rationale.

| ID | Choice | Status | Review trigger / rationale |
|---|---|---|---|
| ADR-001 | Native Windows, local-only, all experts | Accepted user constraint | Explicit user revision only |
| ADR-002 | IQ3_XXS Qwen primary | Accepted experimental | Verified weights; compare useful work and quality |
| ADR-003 | Strata primary / InferSSD control | Accepted experimental | Standalone gain, Gemma control; realistic matched tests |
| ADR-004 | Auto expert placement, DFlash2, 12 GiB cap | Accepted baseline | Manual slots aborted; realistic coding comparison |
| ADR-005 | Deterministic operations first | Accepted prototype | 104 s direct repair vs incomplete 1361 s requests; compare completed matched agents |
| ADR-006 | Specialist-first, one retry then escalate | Accepted prototype | 3 repairs after retry, live escalation; broader evidence needed |
| ADR-007 | Sequential engine lifecycle and primary batching | Accepted prototype | Loading cost and RAM; matched batch speedup unmeasured |
| ADR-008 | Independent acceptance, review boundary | Accepted | Restricted AST or reviewed hash-pinned source; no unrestricted unreviewed execution |
| ADR-009 | Original RIEF, not AstraFlow | Accepted user constraint | Independent benchmark |
| ADR-010 | Isolated Hermes profiles; production later | Accepted prototype | Local API/tools pass, agent timeout; integration gate |
| ADR-011 | Bounded resident host hot tier | Proposed | Engine compatibility and memory evidence |
| ADR-012 | Intermediate specialist model | Proposed | Held-out quality/cost gap |
| ADR-013 | Durable engine lease and resumable queue | Proposed | Cross-process admission and recovery tests |

Lifecycle: proposed -> trial -> accepted/rejected/deferred -> superseded. Include options (including no change), evidence, constraints, consequences, migration, rollback, review trigger. Do not rewrite old rationale; link superseding record. No decision document automatically changes runtime. Evidence: [manifest](../../manifest.json), [journal](../../reports/development-journal.md), [index](../evidence.md).

## Additional proposed decision

ADR-014 — Minimal adaptive model ecosystem and possible intermediate default engine. Status: proposed; related ADR-002/006/012 remain in effect. See [alternatives, constraints and decision gate](../model-ecosystem/architecture-proposal.md) and [evaluation plan](../model-ecosystem/experiment-plan.md). Supersession requires matched local evidence and rollback.

## Strategic workstream proposals (2026-12-05)

Source: [strategy workstream](../strategy/README.md). All **proposed**; none changes runtime or supersedes an accepted ADR. Items in the handoff that restate accepted decisions are mapped, not duplicated: deterministic-first = ADR-005; independent verification as a shared service = extends ADR-008; intermediate models judged on verified productivity = ADR-012/014; execution isolation and permission boundaries = charter + ADR-008 (hardening is backlog WP-09).

| ID | Choice | Status | Review trigger / rationale |
|---|---|---|---|
| ADR-015 | Hermes remains the executive. Hermes-Lab owns hardware, lease, broker, acceptance and evidence (boundary in [Hermes audit](../integrations/hermes.md#integration-boundary-proposed-adr-015)) | Proposed | Installed Hermes already has goals, Kanban, delegation, worktrees and checkpoints; revisit if a live trial shows a blocking limitation |
| ADR-016 | One task/plan state authority: before extending the hermeslab planner/DAG, trial Hermes Kanban/goal/delegation as the long-project layer with Hermes-Lab tasks as execution units | Proposed | Avoid two state machines; decide after WP-08 and a Kanban trial on one project |
| ADR-017 | Reuse-first policy and adoption gate ([vision](../strategy/vision.md#reuse-first-policy), [method](../integrations/README.md)) | Proposed | Applies to every new integration |
| ADR-018 | Project objective stated as verified technical productivity, not intelligence parity ([vision](../strategy/vision.md)) | Proposed (refines charter wording) | User confirmation of charter wording |
| ADR-019 | One authoritative inference broker; no component launches engines; deterministic tools bypass it ([target architecture](../strategy/target-architecture.md#inference-broker-proposed-adr-019)) | Proposed (extends ADR-007/013) | Broker proxy v0 (WP-07) passes canaries |
| ADR-020 | Logical, not physical, agent concurrency; Hermes `max_concurrent_children: 1` on local engines until measured otherwise | Proposed | Broker measurements of batching/concurrency |
| ADR-021 | Mode-specific workflows (Build/Engineer/Research/Experiment/Optimize) extending existing templates; software factory first | Proposed | WP-02/03 results |
| ADR-022 | Validated blueprint library (level A before inclusion) | Proposed | First blueprint WP-10 |
| ADR-023 | Autoresearch-style experiment contract as a first-class workflow, evaluator outside candidate control, no unbounded loops | Proposed | WP-05 |
| ADR-024 | Do not adopt a general orchestration framework (LangGraph, Pydantic AI agent layer) alongside Hermes + hermeslab | Proposed | Revisit if durable-graph checkpoints become a demonstrated gap |
| ADR-025 | Config and measurement before code: try the installed engines' own mechanisms (Strata tuner, conversation cache, prefix checkpoints, InferSSD `--cache-disk`, n-gram spec) before writing any engine-side code ([register](../research/architecture-optimisation/implementation/opportunity-register.md)) | Proposed | First failure of a config-only experiment to reach its gate |
| ADR-026 | Offline replay first: cache, prefix, speculation and context decisions are screened by trace/transcript replay; live arms only confirm winners ([protocols](../research/architecture-optimisation/implementation/experimental-protocols.md)) | Proposed | Simulator fails calibration (EXP-04) |
| ADR-027 | Byte-stable profile prefix (system prompt + tool list) and checkpointing at its end; context ordered by volatility ([R06](../research/architecture-optimisation/inference/speculation-and-context-reuse.md#2-r06-prompt-prefix-and-recurrent-state-reuse)) | Proposed | EXP-02/05 results |
| ADR-028 | No local patches to Strata or InferSSD; engine-side ideas (cost-aware draft windows, cache policies) go upstream with our traces as evidence | Proposed | Upstream refusal plus a gain ≥ 15 % shown by simulation |
| ADR-029 | Sandbox tiers for acceptance/evaluator/agent commands: T0 hardening now, Microsoft MXC ProcessContainer as the target, dedicated offline user as fallback; never WSL/VM; a workspace copy is not a security boundary ([R11](../research/architecture-optimisation/assurance/windows-sandboxing.md)) | Proposed, **conditional** (PR #1 review) | Stays proposed until EXP-12 (synthetic fixtures) passes under the chosen tier, toolchain compatibility is shown and the user rules on MXC telemetry |
| ADR-030 | Hermes profiles are generated local-only: main provider, every auxiliary task, goal judge and delegation pinned to the broker, empty fallbacks, plus an egress assertion in canaries ([R08](../research/architecture-optimisation/orchestration/broker-and-hermes.md#3-r08-hermes-integration-and-ownership-boundary)) | Proposed (extends WP-01) | Any non-loopback connection observed |
| ADR-031 | Routing minimises expected time-to-verified (switch + uncached prefill + decode + failure × escalation) at task/phase granularity; rules stay as hard constraints ([R07](../research/architecture-optimisation/orchestration/broker-and-hermes.md#2-r07-routing-cost-model)) | Proposed | Broker telemetry available (OPP-10) |

ADR-025…031: endorsed in principle by the PR #1 review (2026-12-05); all remain **Proposed** until their acceptance experiments pass. Phase 0 of the [optimisation roadmap](../research/architecture-optimisation/implementation/roadmap.md) (correctness, resource safety, cancellation) gates further inference optimisation.

## Resource directive decisions (2026-12-05)

Numbered ADR-032..035 (first written as ADR-025..028 on 2026-12-05, renumbered 2026-12-06 because PR #1 defines ADR-025..031).

Evidence: [executive report](../../reports/resource-optimisation-20261205.md).

| ID | Choice | Status | Review trigger / rationale |
|---|---|---|---|
| ADR-032 | RAM budget re-admitted at task-step boundaries by controlled relaunch (engine cannot resize live); 1 GiB hysteresis, 600 s minimum age, downgrade only when available < reserve + margin | Trial | A live multi-step task with an actual relaunch; revert with `adapt=False` |
| ADR-033 | `--kv-grow` not used | Rejected (engine disables it for one GPU with a profile) | New engine version or multi-GPU/elastic VRAM |
| ADR-034 | Keep DFlash2 although its draft model halves GPU expert slots (325 vs 680) | Accepted baseline | Net +5 % decode in one run; revisit with a smaller draft or more VRAM |
| ADR-035 | Context by workload: 64K for agents; 16K candidate for single-request repair/ask | Proposed | Repeated matched runs (n >= 3) |
| ADR-036 | Session idleness from every activity source: engine-busy reads, registered clients (interactive Hermes with a progress probe, in-flight requests) with session-bound heartbeats, and session.activity; supervisor, explicit stop and maximum lifetime always win ([incident](../../reports/incident-20261206-interactive-idle-timeout.md)) | Accepted (P0 fix) | First live interactive Hermes use; revisit when an inference broker (ADR-019) can see requests directly |
