# Hermes-Lab living documentation

> **Implementation order (7 December 2026):** Follow the [foundation-first execution order](strategy/foundation-first-execution-order.md) and [master tracker #29](https://github.com/reverez/Athena/issues/29). The original milestone, phase and package IDs below are retained for traceability; their numerical sequence is not a dispatch queue. Existing evidence, acceptance criteria and safety/owner gates remain unchanged.

Baseline: 3 December 2026. Architecture is an evolving prototype, not a frozen mandate.

| Document | Purpose |
|---|---|
| [Charter](charter.md) | Mission, constraints and success gates |
| [Status](status.md) | Verified capabilities and blockers |
| [Architecture](architecture.md) | Components, contracts, boundaries and target design |
| [Operations](operations.md) | Native setup, commands, lifecycle and recovery |
| [Safety policy](safety-policy.md) | Hardware supervisor, sensors, limits, RAM admission, receipts; no raw storage queries |
| [User guide](user-guide.md) | v0.1 entry point `hermeslab.ps1`: sessions, chat, agent, autonomous tasks, cancel, recover, apply |
| [Runtime interfaces](runtime-interfaces.md) | State files, lease, session and task schemas, file ownership between agents |
| [Release readiness](release-readiness.md) | v0.1 acceptance gates, tests, honest limits and next steps |
| [Evaluation](evaluation.md) | RIEF, quality gates and controlled experiments |
| [Offline experiment engine](experiment-engine.md) | Pinned evaluator, candidate ledger and deterministic replay |
| [Offline ODE experiment pilot](experiment-pilot.md) | Synthetic cost optimisation and fresh-seed reproduction |
| [Evidence](evidence.md) | Raw run references and measured results |
| [Research](research.md) | Prior findings, external references and candidates |
| [Roadmap](roadmap.md) | Ranked workstreams and milestone gates |
| [Decisions](decisions/README.md) | Decisions and supersession |
| [Ideas](ideas/README.md) | Research hypothesis backlog |
| [Contributing](contributing.md) | Collaboration and maintenance |
| [Development operating model](development-operating-model.md) | Provider-neutral roles, workload allocation, review and release gates |
| [Templates](templates/README.md) | Decision, idea, experiment and handoff templates |

Authoritative recorded state: [manifest](../manifest.json), [development journal](../reports/development-journal.md), [experiments](../experiments/), [benchmark reports](../benchmarks/), [scripts](../scripts/) and [config](../config/). Raw receipts determine measurements, executable code determines current behavior, latest explicit user directives determine requirements. Preserve corrections instead of erasing old evidence.

New developer: charter -> status -> operations -> roadmap. Performance researcher: evidence -> evaluation -> research -> ideas. Agent developer: architecture -> evaluation -> decisions. Returning after a limit: status, recent journal, next roadmap item, exact relevant code. Do not load the entire documentation tree every turn.

## Software Factory and reviewed verification

[Software Factory](software-factory/README.md) - offline Spec Kit mapping, Python CLI blueprint,
supervised draft submission and independent requirement checks. The attended Build-mode pilot is pending.

## Additional research workstream

[Local model ecosystem](model-ecosystem/README.md) — reviewed candidate registry, five-tier architecture proposal, local evidence corrections and staged model-selection experiments. This is a proposed parallel workstream, not a replacement for the current roadmap.

## Strategic architecture workstream (proposed, 2026-12-05)

[Strategy](strategy/README.md) — vision, target architecture, workflows, evaluation strategy and prioritized backlog. [Integrations](integrations/README.md) — Hermes capability audit, ecosystem atlas and feasibility matrix. Proposals only: they do not change runtime, the manifest or accepted ADRs. [Architecture optimisation research](research/architecture-optimisation/README.md) — installed-engine capability audit, SSD/expert caching, speculation and context reuse, broker and Hermes boundary, repository context, Windows sandboxing, opportunity register, protocols and roadmap (2026-12-05).
