# Capability and open-source reuse atlas

Date: 2026-12-06. Status: **research proposal**, not a change to runtime or accepted ADRs. Scope: the user's explicit direction to investigate all practical use domains before selecting reusable components, and **not to train models on this hardware**. No fine-tuning, distillation, RL, or training-runtime integration is recommended. Prompt/configuration/skill improvement with frozen weights is in scope.

## Executive decision

Build Athena as an integration of small, independently valuable mechanisms rather than a collection of competing agent frameworks. Retain the existing native Windows runtime, Hermes as the proposed executive, and one inference owner. DeepSeek Harness is a strong reference for a minimal execution profile and cache-friendly context, not a required dependency. Existing tools that already solve deterministic problems are often more valuable than another model.

This extends, not supersedes, [vision](../../strategy/vision.md), [target architecture](../../strategy/target-architecture.md), [ecosystem atlas](../ecosystem-atlas.md), [architecture optimisation research](../../research/architecture-optimisation/README.md), [evaluation](../../evaluation.md) and [decisions](../../decisions/README.md). The prior R01–R12 work is not repeated. The capability IDs below are local to this atlas, not new ADRs or reserved workstream numbers.

## Reading order

1. This file: scope, use cases and ownership.
2. [Source evaluations](source-evaluations.md): technical mechanisms, alternatives, limitations and smallest tests.
3. [Research literature](literature.md): paper-to-implementation mapping.
4. [Adoption and implementation plan](adoption-plan.md): contracts, gates, sequencing and explicit non-adoptions.

## Operating envelope

Native Windows 11, Core Ultra 9 285H, RTX 5070 Laptop ~8 GB VRAM, 32 GB physical RAM, NVMe; one inference engine under lease/admission/supervisor, no cloud inference fallback, no expert pruning, no raw storage queries, no WSL/Docker/VM for this system without explicit change to constraints, no uncontrolled paging, no new installations or downloads without permission. Network retrieval is distinct from inference and from permission to send private data. All generated code is untrusted. Workspace copies and Job Objects are not filesystem/network security boundaries. No training on reference hardware.

As of the recorded v0.1 checkpoint in [status](../../status.md), native Qwen/Gemma, supervised sessions, durable tasks and limited held-out evaluation work. Many capabilities below are targets; they must not be described as already operational. The latest GitHub documentation includes the R01–R12 research. This review does not inspect live machine state or uncommitted work.

## Capability inventory (use cases before technology)

| ID / domain | Typical tasks and deliverables | Deterministic first | Neural work where useful | Acceptance / permissions |
|---|---|---|---|---|
| C01 Software creation (Build) | CLI, API, libraries, desktop apps, websites, Obsidian plugins, simulation and research software; build, tests, install guide | Templates, dependency resolution, scaffold, compiler, formatter, package manager | Requirements, architecture tradeoffs, nontrivial implementation | Build + hidden functional requirements; scoped workspace; dependency installs/deployments approved |
| C02 Software engineering (Engineer) | Repo onboarding, bug reproduction, patch, refactor, migration, review, documentation sync, performance investigation, test generation | Search, AST/LSP, refactor APIs, git diff, linters, tests, profiler | Localization ambiguity, candidate edits, interpretation | Fail-then-pass reproduction + regression + scope; source apply explicit |
| C03 Research (Research) | Search literature, bibliography, study selection, claim extraction, comparison, gap/hypothesis generation, reproduce a result, review manuscript | Metadata API, DOI dedup, parser, reference resolver, citation checks | Ranking, interpretation, synthesis, hypothesis criticism | Claims cite source spans; uncertainty, negative results; licensed retrieval; no publication without approval |
| C04 Computation (Experiment) | Numerical/symbolic math, vehicle physics, discrete-event networks, sensitivity analysis, Monte Carlo, statistical analysis, plots | NumPy/SciPy/SymPy/SimPy, fixed seeds, numerical solvers | Design assumptions, select methods, explain results | Invariants, analytic baseline, error tolerance, seeds and resource cap |
| C05 Optimization (Optimize) | Inference flags, algorithm latency, test speed, configuration, experiment design, code optimization | Grid/random/TPE search, fixed evaluator, measurement and ledger | Generate hypotheses or code candidates when useful | Fixed gates, fresh-seed reproduction, budget, rollback, no evaluator changes |
| C06 Knowledge (cross-domain) | Project index, semantic/lexical lookup, cross-session recall, evidence store, technical wiki, decisions and skills | SQLite FTS5, content hashes, link graph, incremental parsing | Query interpretation, bounded summary, proposed memory | Retrieval recall under token budget, stale invalidation, privacy/access control; Hermes owns personal memory |
| C07 Documents (Productivity/Research) | Markdown, technical reports, papers, textbooks, study notes, document conversion, tables/slides | Markdown/AST, Pandoc, native document libraries, citation formatting | Drafting and explanation | Source/claim coverage, schema, render check, links and equations; do not invent citations |
| C08 Data (Productivity/Experiment) | CSV/JSON/Parquet cleaning, joins, query, statistics, exploratory analysis, dashboards, reports | DuckDB/SQLite, pandas/Polars, Python, plotting | Translate questions to query, explain patterns | Read-only query by default, reproducible transformations, numeric cross-check and schema validation |
| C09 Automation (Productivity/Engineer) | Browser research, web regression tests, local GUI work, file workflows, MCP/API adapters, recurring tasks | Playwright scripts/CLI, native UI Automation, typed API/MCP, scheduler | Navigate uncertain UI, plan multi-step actions | Explicit scope, dry run, approvals for writes/transactions, no credential exposure, no remote inference |
| C10 Project management (executive) | Goals, milestones, dependency graph, issue/PR drafting, resumable tasks, handoffs, status reports | Existing task events, git, Kanban, validation, scheduler | Prioritization and decomposition | One owner per task status; verification governs done; external writes explicit |
| C11 Adaptive intelligence (cross-domain) | Model choice, tool schema reliability, context budgets, stable prompts, prompt search, skill refinement, replay | Rules, schema validation, cache keys, telemetry, replay and metric computation | Frozen-model prompt candidate/skill synthesis only | Held-out comparison of correctness and time; no training, no silent policy changes |
| C12 Runtime administration (cross-domain) | Admission, queueing, cancellation, logs, bounded recovery, resource diagnostics, security audit | Existing daemon/lease/supervisor, OS policy, receipts | Explain anomalies, propose configuration | Fail closed on cleanup/admission uncertainty; no raw storage; never kill unrelated processes |

These 12 categories cover broad practical technical work; they are not an exhaustive set of every human task. Existing six utilization domains remain the organizing product modes. A single task can traverse several capabilities, e.g. C03 literature → C04 experiment → C08 analysis → C07 report. Do not add one service per category.

## Shared architecture and ownership

```mermaid
flowchart TD
  U[User objective] --> H[Hermes executive]
  H --> W[Athena workflow and task execution]
  W --> D[Deterministic tools and validated blueprints]
  W --> N[Bounded neural worker]
  N --> B[Single Athena inference broker - target]
  B --> R[Lease and supervised native engines]
  W --> K[Project knowledge and source ledger]
  D --> V[Independent verifier]
  N --> V
  V --> E[Acceptance receipts and delivery]
  E --> H
```

The diagram is a proposed architecture; the broker and some workflows remain targets. Deterministic tools bypass inference. Local model adapters never launch their own engines. Hermes remains the proposed owner of conversation, memory, goals and delegation. The runner owns execution units and deliverables; verifier owns verdicts; daemon owns engine lifecycle; a project/source index can be an embedded disposable derivative, not another task manager. An optional worker can return a patch and receipt without becoming an executive.

## Decision method

For each candidate: define gap → check installed Hermes/engine/tooling → compare configuration, method, library, subprocess, service/fork (in that order) → check pinned licence/dependencies, native support, resource and security requirements → choose a smallest offline test → authorize any live experiment → decide using time to independently verified useful work. Do not adopt on popularity, novelty, benchmark prestige or the fact a paper exists.

Evidence convention for this atlas: A = local measured receipt (none generated here); B = existing Athena/installed-source findings reported by its docs; C = directly read upstream source/documentation or paper abstract; D = publisher/third-party reported numbers; E = proposed integration or unverified feasibility. Some older Athena integration docs use a different B/C convention; keep provenance labels explicit rather than comparing letters mechanically. A README blob SHA identifies the observed file only, not a pinned runnable revision. All candidate versions/licenses must be checked at a specific revision before use. No external benchmark figures are local predictions.

## Research coverage and limits

DeepSeek Harness, QLoRA and existing Athena integration work were already examined in the conversation; this atlas consolidates and extends those findings, excluding training. Source evaluations distinguish directly inspected README/config/documentation from screening references. No installs, local executions, full security audits, or compatibility benchmarks were performed; no performance claims beyond existing recorded evidence. Use the existing R01–R12 source registry for inference internals. Add further sources only when they address a named use case or measured deficiency.

## Recommended direction

P0: correctness and supervision, local-only Hermes configuration, spec-derived checks, inexpensive deterministic tools and retrieval, then proven context reuse. P1: structured software workflows, research parsers/claim ledger, bounded prompt and tool optimization, data/simulation blueprints. P2: controlled automation, advanced retrieval, optional worker comparison, evolutionary optimization only if a gap remains. No weight training. Do not adopt any of these by virtue of this document alone.
