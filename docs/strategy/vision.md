# Vision, principles and reuse-first policy

Status: **proposed** (2026-12-05). It refines, but does not replace, the [charter](../charter.md). The charter mission already says "optimize verified useful work per elapsed time … frontier-level intelligence is an aspiration". This document makes that the primary framing (proposed ADR-018).

## Mission
Hermes-Lab is a **locally executing autonomous software-engineering and computational-research platform**. It reproduces a substantial share of the *practical productivity* people get from Claude Code / Codex with frontier models on technical work, without provider inference quotas. It runs on the user's existing laptop and integrates existing open-source systems rather than reinventing them.

It is **not** a project to reproduce frontier general intelligence. It need not match Opus on reasoning benchmarks. It must maximize the volume and quality of verified technical work under real compute, thermal, storage and safety constraints.

## Primary metric
**Independently verified useful work per unit of elapsed time**, subject to correctness, reliability, resource and security constraints. Consequences:
- Prefer the smallest model or plain program that reaches the acceptance bar. A 30 s correct answer beats a 5 min correct answer.
- A larger model earns its cost only where it produces work the smaller one reliably cannot.
- Count accepted tasks, not generated candidates, tokens/s or benchmark prestige.
- Local inference removes quotas, not physics. Every hour of Qwen decode is real heat, SSD reads and electricity.

## Hardware envelope (binding)
ASUS ROG Zephyrus G16 GU605CP: Core Ultra 9 285H, RTX 5070 Laptop (~8 GB VRAM), 32 GB RAM (~31.4 GiB usable), NVMe, Windows 11. The binding constraints are in the [charter](../charter.md) and [safety policy](../safety-policy.md): native Windows inference, no WSL/Docker/VM for inference, no cloud inference fallback, no expert pruning, adaptive admission, supervised processes, **no raw NVMe/storage queries**. Network research retrieval and authorized deployment are separate permissions from inference.

## Six utilization domains (shared workflows, not six apps)
| Domain | Typical work | Primary workflow |
|---|---|---|
| 1 Software creation | apps, APIs, libraries, plugins, tools from requirements | Software factory |
| 2 Software engineering | repo comprehension, bug fixes, features, refactors, migrations | Engineer (repair/extend) |
| 3 Autonomous research | literature, hypotheses, reproduction, evidence synthesis | Research laboratory |
| 4 Simulation | vehicle physics, scheduling, networking, numerical models | Experiment (with simulation blueprint) |
| 5 Continuous optimization | improve a metric under constraints | Optimize (experiment loop) |
| 6 General productivity | docs, extraction, reports, planning | Chat / document workflows |

## Operating modes (proposed)
Each mode must differ in **workflow, permissions and acceptance**, not just in its prompt.

| Mode | Distinct mechanics | Default permission | Acceptance |
|---|---|---|---|
| Chat | single session, no workspace writes | plan-only | none / user |
| Build | spec → plan → tasks DAG → implement → integrate → deliver | supervised | spec-derived checks + tests + build |
| Engineer | localize → reproduce → patch → regress | supervised | failing-then-passing test, hidden checks, scope |
| Research | retrieve → organize → claim ledger → report | plan-only + network read | source-grounded claims, evidence levels |
| Experiment | baseline → hypothesis → candidate → fixed evaluator → keep/discard | bounded autonomous | evaluator outside candidate control |
| Optimize | experiment loop with a numeric objective and budget (LLM or Optuna) | bounded autonomous | metric + correctness gate + reproduction |

These map onto the existing nine hermeslab workflow templates and `plan|supervised|autonomous` modes. Extend them; do not create a parallel mode system.

## Principles
1. **Productivity over isolated intelligence.**
2. **Reuse before redevelopment.** Original engineering targets the integration gaps: local inference, hardware protection, resource-aware scheduling, workflow coordination and independent acceptance.
3. **Deterministic execution before inference.** Indexing, dependency analysis, tests, formatting, git, hashing, metrics, numeric search and resource accounting run as plain software. Deterministic tools do **not** go through the inference broker.
4. **Evidence-driven evolution.** Idea → feasibility → bounded experiment → evidence → decision → implementation → validation. Keep failures and rejected alternatives.
5. **Deployment before perfection.** Integrations are adopted incrementally behind stable contracts and can be replaced.

## Reuse-first policy
Before building any capability:
1. **Check Hermes first** ([audit](../integrations/hermes.md)). If a feature exists, prefer configuration, a skill or a supported extension point.
2. **Check the [atlas](../integrations/ecosystem-atlas.md)** for an established project. Assess it with the [method](../integrations/README.md).
3. **Choose the lightest reuse:** method or prompt only, then templates, then a library dependency, then a subprocess worker, then a vendored component, then a fork. Forks need an ADR.
4. **Build original code** only for a demonstrated gap. Record the gap and the alternatives rejected.
5. **One owner per concern.** Never run two state machines, two schedulers or two inference launchers for the same thing.
6. **Pin and isolate.** Pin versions or commits. Install into Hermes-Lab-local environments only. Review licence and supply-chain risk. Do not install competing frameworks side by side without a written comparison purpose.
