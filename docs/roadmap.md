# Adaptive roadmap

> **Implementation order (7 December 2026):** Follow the [foundation-first execution order](strategy/foundation-first-execution-order.md) and [master tracker #29](https://github.com/reverez/Athena/issues/29). The original milestone, phase and package IDs below are retained for traceability; their numerical sequence is not a dispatch queue. Existing evidence, acceptance criteria and safety/owner gates remain unchanged.

The order below is a recommendation based on the recorded baseline, not an immutable project plan. Reprioritize when evidence changes. Link new directions to the idea and decision registers.

## M0 — feasibility (bounded scope achieved)
Verified native engines, model artifacts, repairs, specialist retry, sequential escalation and two-task primary batch. No production readiness claim.

## M1 — realistic Qwen performance and stability (P0)
Exit: repeatable improvement on fixed coding prompts, no verification loss, no watchdog breach; actual flags captured. Reproduce or isolate the prior CPU-pool stall.
- P0-01: one-variable 10 vs 6 workers, verify actual engine flags. Repeated matched prompts and comparable memory/thermal state.
- P0-02: short-prompt prefill, CPU/GPU share and overlap experiments.
- P0-03: reproduce 9/10 CPU worker stall, inspect upstream source/issue, regression.
- P0-04: DFlash2 vs suffix on realistic coding, not only warmed text.
- P0-05: full-run physical I/O, CPU/GPU, memory and temperature telemetry.
- P0-06: inspect partial host-cache support without forcing full expert arena.

If bounded trials show little improvement, prioritize an intermediate model and native Qwen-tin mechanism feasibility rather than endless tuning.

## M2 — lifecycle and durable orchestration (P1)
Exit: safe bounded reuse, matched batch advantage, recoverable tasks, ownership and cleanup.
- Matched same-task separate-launch vs batch comparison.
- Measure startup, warmup, requests and shutdown separately.
- Durable batch cursor/resume only unfinished jobs; replay evidence before resumption.
- Proposed exclusive session lease, stale-owner recovery and Windows-native locking; existing port checks are not complete mutual exclusion.
- Queue admission, cancellation, idle deadline, health checks.
- Live Hermes native file-tools variant vs terminal-only, same task.

## M3 — meaningful intelligence (P1, parallel design)
Exit: held-out original multi-file RIEF suite, independent complete acceptance, latency and failures across specialist/primary/routed/direct/Hermes.
- Generate repositories with interacting bugs, contracts, dependency changes, hidden tests and reproducible seeds.
- Include document reasoning, codebase analysis, refactor and tool recovery.
- Compare intermediate specialist only after measurable quality/cost gap and disk authorization.
- Assess failure/uncertainty; don't assume a finite test set is complete.

## M4 — actual context and endurance (P1/P2)
Exit: actual 16K, 32K and 64K Qwen input, retrieval and reasoning quality; 2h then 8h bounded workloads. Track degradation, RAM, SSD temperature and physical traffic. May defer long context if the strategy avoids it; do not claim untested capability.

## M5 — Hermes integration and release (P2)
Exit: isolated local profile exposes verified workflows, supported model capabilities, approval intact, recovery and rollback, user acceptance on realistic tasks. External integrations only after core reliability.

## M6 — growth (proposed)
Specialist streams, context/memory retrieval, richer project scheduling, intermediate models, native engine adaptations, alternative quantizations/hardware, Obsidian/Discord/GitHub. Each addition requires evidence and a migration path. No automatic scope expansion.

## Prioritization and change control
Rank by impact on verified work, intelligence, risk, effort and evidence strength. Prefer reversible experiments. Preserve negative results. A new direction can supersede the current architecture with an ADR and rollback plan. User constraints supersede roadmap. Update status, relevant docs, manifest and journal only as warranted.

## Parallel model-selection workstream (proposed)

[MS0–MS4 experiment plan](model-ecosystem/experiment-plan.md) links model compatibility and controller/intermediate/specialist comparison to existing M1 and M3. Begin with read-only native Windows compatibility of LFM3-1.7B and Qwen3.6-35B-A3B. Retain Strata optimization and baseline models. No model download, default-engine change or additional simultaneous inference authorized by this proposal. Prioritize the smallest falsifiable experiment and choose a direction after measured quality-adjusted latency.
