<div align="center">

<img src="docs/assets/athena-banner.svg" alt="Athena — Wisdom through evidence. A classical owl and olive-branch emblem." width="100%">

# Athena

**A research platform for resource-aware local intelligence, verified engineering and reproducible experimentation.**

[![CI](https://github.com/reverez/Athena/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/reverez/Athena/actions/workflows/ci.yml)
![Native Windows](https://img.shields.io/badge/platform-Windows%2011-88343e?style=flat-square)
![Python 3.12](https://img.shields.io/badge/python-3.12-88343e?style=flat-square)
![Local inference](https://img.shields.io/badge/inference-local%20only-88343e?style=flat-square)
![Supervised prototype](https://img.shields.io/badge/stage-supervised%20prototype-765b58?style=flat-square)
![All rights reserved](https://img.shields.io/badge/licence-all%20rights%20reserved-514649?style=flat-square)

[Overview](#overview) · [Architecture](#architecture) · [Benchmarks](#benchmarks) · [Reproducibility](#reproducibility) · [Getting started](#getting-started) · [Roadmap](#roadmap) · [Documentation](#documentation)

</div>

> **Research status — 6 December 2026.** The v0.1 supervised-use baseline exists; the formal Release A gate remains open. The combined offline integration is under [PR #58](https://github.com/reverez/Athena/pull/58). Neither production readiness, unrestricted autonomy nor equivalence to Claude Code/Opus or Codex has been demonstrated. For current acceptance state, consult the [master tracker](https://github.com/reverez/Athena/issues/29), [status](docs/status.md) and [release readiness](docs/release-readiness.md).

## Overview

Named after Athena, the Greek goddess of wisdom, craft and strategic warfare, the project takes its identity from the owl and the olive branch: careful observation, disciplined judgment and deliberate action. The name expresses a design principle, not a claim of artificial wisdom.

**Research question:** How much independently verified technical work can a local AI system complete per unit of elapsed time on consumer hardware?

Rather than treating model size or token throughput as a proxy for capability, Athena combines memory-aware inference, native agent tooling, deterministic execution, persistent task state and independent acceptance checks. It preserves all routed experts in its primary MoE model and prioritises measured, reversible improvements over speculative architecture changes.

| Research pillar | Engineering principle |
|:--|:--|
| **Observation** — local inference | Measure real model behaviour, resource consumption and elapsed time on consumer hardware. |
| **Judgment** — verification | Judge proposed changes against explicit contracts and deterministic acceptance checks, preserving failures. |
| **Method** — reproducible experimentation | Pin artifacts and baselines; test controlled changes, repeat measurements and retain evidence. |

**Naming.** Athena is the platform. Hermes-Lab is its existing runtime layer, Python package (`hermeslab`), local directory and CLI entry point (`hermeslab.ps1`). Hermes Agent supplies native agent interaction and tools; Athena owns durable task state, resource admission and acceptance. The proposed deeper Hermes executive integration is separate from the existing implementation.

### Current capabilities

| Capability | Evidence / maturity |
|:--|:--|
| Native Qwen and Gemma inference | Measured on the reference laptop |
| Interactive CLI and Hermes agent | Supervised-use baseline; attended lifecycle acceptance pending |
| Nine durable workflows, routing and recovery | Implemented; offline and selected live evidence |
| Machine-wide lease, resource supervisor and cleanup | Integrated on `main`; release acceptance pending |
| Held-out multi-file engineering benchmarks | Original fixtures and independent scoring; limited live sample |
| Shared inference broker and local auxiliary routes | Offline integration candidate; live activation pending |
| Specification-driven Factory and reviewed verifier | Offline integration candidate; end-to-end model pilot pending |
| Experiment Engine and cache-policy simulator | Offline integration candidate; real calibration and model-driven trials pending |
| Literature claim ledger, scientific reproduction and controlled self-optimisation | Research roadmap |

Evidence: [runtime interfaces](docs/runtime-interfaces.md), [release readiness](docs/release-readiness.md), [combined preview #58](https://github.com/reverez/Athena/pull/58) and [master tracker #29](https://github.com/reverez/Athena/issues/29).

## Architecture

### Implemented runtime

```mermaid
flowchart TB
    U["User objective / CLI"] --> T["Durable task runner"]
    T --> C["Deterministic context and planning"]
    C --> R{"Step router"}
    R -->|"Agent step"| H["Hermes Agent"]
    R -->|"Bounded generation"| A["Local model adapter"]
    R -->|"Mechanical work"| D["Deterministic tools"]
    H --> A
    A --> E["Local engine session"]
    E --> Q["Strata / Qwen primary"]
    E --> G["InferSSD / Gemma specialist"]
    S["Lease · admission · resource supervisor"] -.-> E
    H --> W["Disposable workspace"]
    A --> W
    D --> W
    W --> V["Acceptance and verification"]
    V -->|"Pass"| P["Receipts and proposed patch"]
    V -->|"Fail"| F["Bounded correction / escalation"]
    F --> R
    P --> O["Explicit owner apply"]
    classDef control fill:#652832,stroke:#bd8c80,color:#ffffff
    classDef compute fill:#302428,stroke:#a98782,color:#ffffff
    classDef evidence fill:#51413a,stroke:#ccb398,color:#ffffff
    class T,R,S control
    class H,A,E,Q,G,D compute
    class V,P,O evidence
```

The diagram describes the existing runtime conceptually, not a guarantee that every arbitrary command is confined. Engines are mutually exclusive; the two model nodes represent alternative session choices, not concurrent residency.

### Memory hierarchy and model routing

```mermaid
flowchart LR
    I["Inference request"] --> M{"Admitted model"}
    M -->|"Primary"| Q["Full-expert Qwen MoE"]
    M -->|"Specialist"| G["Gemma E4B"]
    Q --> V["GPU: dense weights, KV and hot experts"]
    V -->|"Miss"| R["Bounded resident RAM expert tier"]
    R -->|"Miss"| S["SSD-backed expert weights"]
    S --> V
    G --> K["Native InferSSD runtime"]
    classDef tier fill:#652832,stroke:#bd8c80,color:#ffffff
    class V,R,S tier
```

The primary model is Qwen3.8-Flash-Next GSQ-RCO IQ3_XXS with full routed experts; Gemma 4 E4B QAT Q4_0 is the fast specialist. On this hardware, expert misses, cache capacity, context and draft buffers compete for resources. Logical expert reads are not equivalent to physical SSD traffic.

### Research direction

The target architecture adds a single shared inference broker, specification and experiment contracts, independent verification as a cross-cutting service, and controlled reuse of Hermes skills and delegation. Deterministic workers bypass inference entirely. The broker is implemented offline in [#52](https://github.com/reverez/Athena/pull/52) and [#53](https://github.com/reverez/Athena/pull/53) and included in [#58](https://github.com/reverez/Athena/pull/58); daemon activation and real overhead validation remain pending.

Read [architecture and contracts](docs/architecture.md), [target architecture](docs/strategy/target-architecture.md), [model ecosystem](docs/model-ecosystem/README.md) and [architecture optimisation research](docs/research/architecture-optimisation/README.md).

## Benchmarks

The primary performance objective is quality-adjusted end-to-end productivity, not a peak generation rate. The table records representative measurements with the scope of each result.

All values below are **historical measurements**, not guarantees or estimates for arbitrary workloads. Different tasks, models, context configurations and sampling conditions are not interchangeable.

<div align="center">

<img src="docs/assets/athena-prefill.svg" alt="Historical short repair prefill: 44.8 seconds baseline, 8.4 to 11.5 seconds with the resident RAM expert tier." width="100%">

</div>

### Selected measurements

| Workload | Measured result | Interpretation |
|:--|--:|:--|
| Qwen / short chat, 4K context | **7.30 tok/s** median | 3 requests; range 6.9–8.1; speed only |
| Qwen / warm English, 1,024 tokens, DFlash2 | **9.2–9.4 tok/s** | 2 runs; correctness ungraded; local raw receipts |
| Qwen / short repair prefill | **44.8 → 8.4–11.5 s** | Historical RAM-tier comparison; ~455 input tokens |
| Qwen / two-task primary requests | **156.3 → 38.6 s** | Historical comparison; both tasks scored 1,442/1,442 checks combined |
| Qwen / Hermes shift-roster matrix | **5.29–5.98 tok/s** | 4 runs, 3 hidden-test passes; 275–363 s task wall time |
| Gemma / bounded arithmetic | **81.22–83.13 tok/s** | 3/3 exact tasks; not comparable to Qwen agent coding |
| Gemma / long-input retrieval | **59,852 input tokens** | Correct reference; 24.13 s; one retrieval workload |
| Qwen / original held-out multi-file benchmark | **3/4 runs passed** | Small historical sample; CLI repeat also missed 2 requirements |

Sources: [registered Strata short-chat benchmark](benchmarks/results/strata-registered-20261203/2026-12-03-community-rtx-5070-laptop-gpu-qwen3-8-flash-next-iq3-xxs/README.md), [status checkpoint](docs/status.md), [evidence index](docs/evidence.md), [resource optimisation report](reports/resource-optimisation-20261205.md).

### What the evidence does *not* establish

- Warm text throughput does not establish realistic coding throughput or quality. The 10 tok/s goal is a research target.
- The resident-memory prefill improvement does not imply an equivalent decode or whole-task speedup.
- A 64K configured context is not 64K occupied input; Qwen long-context correctness remains to be demonstrated.
- Thousands of oracle checks on individual candidates are not thousands of independent engineering tasks.
- A candidate passing visible tests can still fail hidden requirements. Small-sample pass rates are descriptive, not population estimates.

### Research previews — not deployed capabilities

| Experiment | Recorded result | Evidence class |
|:--|:--|:--|
| Expert-cache simulator ([#57](https://github.com/reverez/Athena/pull/57)) | 103 targeted checks; 32 synthetic policy/budget arms replayed exactly | Offline/synthetic; live calibration pending |
| Software Factory pilot fixture ([#64](https://github.com/reverez/Athena/pull/64)) | Reference 29/29 black-box checks; all 9 mutants detected | Fixture validation, not model-generated application success |
| Numerical optimisation pilot ([#59](https://github.com/reverez/Athena/pull/59)) | 128,000 → 5,920 right-hand-side calls; fresh-seed reproduction; no improvement in the negative control | Offline CPU-only deterministic optimiser, no LLM |
| Combined integration ([#58](https://github.com/reverez/Athena/pull/58)) | Portable CI passed on reviewed candidate | Offline integration evidence, not release approval |

## Evaluation methodology

Athena's RIEF evaluation separates **output correctness**, **agent completion**, **resource efficiency** and **operational safety**. Its principal objective is:

```text
verified task completions / total elapsed time
```

Total time includes loading, prefill, decode, tool execution, verification, retries, switching and recovery. Report the workload, sample size and failure outcomes alongside any score.

```mermaid
flowchart LR
    A["Hypothesis and fixed contract"] --> B["Pinned baseline"]
    B --> C["One-variable experiment"]
    C --> D["Independent correctness gate"]
    D -->|"Pass"| E["Repeat / fresh seeds"]
    D -->|"Fail"| F["Record negative result"]
    E --> G["Resource and latency comparison"]
    G --> H["Reviewed decision and receipt"]
    F --> H
    H --> I["Owner-approved promotion or rejection"]
    classDef evidence fill:#51413a,stroke:#ccb398,color:#ffffff
    class D,E,H evidence
```

The [evaluation protocol](docs/evaluation.md) defines the task levels, independent scoring, controlled variables, warm/cold comparisons, timing boundaries and uncertainty reporting. The [experiment evidence](experiments/) and [benchmark definitions](benchmarks/) preserve recorded results and evaluation inputs.

## Requirements and policy

| Reference environment | Configuration |
|:--|:--|
| Operating system | Native Windows 11 |
| CPU | Intel Core Ultra 9 285H |
| RAM | 32 GB installed |
| GPU | NVIDIA RTX 5070 Laptop, 8 GB VRAM |
| Storage | NVMe SSD; Qwen source shards ~75.84 GB plus derived expert pack ~42.91 GB, other runtime/model files and safety reserve |
| Control runtime | Python 3.12, psutil |
| Engines | Strata control 0.2.24 / engine 0.1.72; InferSSD 261203.454 (recorded baseline) |

Other hardware is unvalidated. Storage figures describe recorded artifacts, not a complete installation-space guarantee. Refer to the [hardware snapshot](config/hardware.json), [manifest](manifest.json), [reproducibility guide](docs/reproducibility.md) and [operations manual](docs/operations.md) before installation.

Native Windows only; no WSL, Linux containers, Docker or cloud inference fallback. No expert pruning. Do not duplicate weights or download models without authorization.

## Reproducibility

- **Pin artifacts:** model revisions, quantisation, runtime versions, SHA-256 hashes, context, KV and actual engine flags.
- **Pin workloads:** original task specifications, public and hidden checks, evaluator revisions, seeds and initial workspace.
- **Record execution:** request timings, tokens, cache statistics, resource readings, failures, ownership and cleanup outcomes.
- **Preserve evidence:** new runs receive separate receipts; do not overwrite historic results or omit negative findings.

Tracked source, metadata, benchmark definitions and selected structured receipts are available in Git. Model weights, engine binaries, raw prompts, candidates, live state and sensitive logs remain local. Consequently, some historical links refer to local-only material, and an external reviewer cannot independently re-score the original candidates from the repository alone.

See [reproducibility](docs/reproducibility.md), [evaluation](docs/evaluation.md), [evidence](docs/evidence.md) and [development journal](reports/development-journal.md).

## Getting started

### Offline development and validation

From a clean clone, use native Python 3.12 with the test dependency `psutil` installed in an approved environment. These checks use temporary state and do not launch inference engines or download models.

```powershell
python -B scripts/Test-HermesLabRuntime.py
python -B scripts/Test-ResourceSupervisor.py
python -B scripts/Test-DaemonCleanup.py
python -B scripts/Test-InferenceLease.py
python -B scripts/Test-MultiFileTask.py --task all
python -B scripts/Check-DocLinks.py --warn-only
```

See the [portable CI workflow](.github/workflows/ci.yml) for the complete current suite. Fixture validation is not evidence that a model can solve the fixtures.

### Supervised local use

After installing the approved, pinned runtimes and models according to [operations](docs/operations.md), use the canonical Hermes-Lab checkout:

```powershell
.\hermeslab.ps1 status
.\hermeslab.ps1 workflows
```

The [user guide](docs/user-guide.md) documents session start/stop, interactive agents, task submission, approvals, cancellation, recovery and explicit patch application. Live runs are attended and require owner authorization, a quiet-machine preflight and admission through the shared lease and resource supervisor. Do not start a live engine from an offline worktree.

## Safety and limitations

Athena treats generated code as untrusted. Hardware protection is a release constraint, not an optional tuning parameter.

| Enforced or supervised control | Boundary / limitation |
|:--|:--|
| Single machine-wide inference lease | Prevents competing supervised launches; not a security boundary |
| RAM admission, resource telemetry, abort thresholds | Sensor coverage is incomplete; SSD and CPU temperature unavailable |
| Owned-process cleanup and recovery barrier | Do not clear unverified cleanup or terminate unrelated processes |
| Disposable workspace and explicit patch apply | Not filesystem confinement |
| Windows Job Objects for bounded evaluator/tool execution | Resource/lifetime control, not filesystem or network isolation |
| Scrubbed environment and local inference policy | Not an OS-level network-denial guarantee |
| Deterministic acceptance and reviewed checks | Finite tests cannot guarantee general correctness or verifier confidentiality |

Never use raw storage/NVMe queries on the reference machine. Do not weaken approvals, resource thresholds or recovery gates. Unattended or unrestricted execution is not established. See [safety policy](docs/safety-policy.md), [release readiness](docs/release-readiness.md) and [execution-boundary issue #11](https://github.com/reverez/Athena/issues/11).

## Roadmap

> **Current implementation priority (7 December 2026):** use the [foundation-first execution order](docs/strategy/foundation-first-execution-order.md) and [master tracker #29](https://github.com/reverez/Athena/issues/29) before historical roadmap numbering. Preserve all existing release and safety gates.

These are the product milestones tracked in [issue #29](https://github.com/reverez/Athena/issues/29), distinct from the historical M0–M6 engineering roadmap and architecture-optimisation phases.

| Milestone | Scope | Current evidence class |
|:--|:--|:--|
| M1 · Operational Alpha | Supervised runtime, lifecycle, recovery and release | Integrated baseline; attended acceptance pending |
| M2 · Software Factory | Specifications, delegation, independent checks and application delivery | Offline implementation / pilot preparation |
| M3 · Efficient Intelligence | Routing, model selection, prefill/decode, cache and endurance | Measured baseline / controlled research |
| M4 · Autonomous Experimentation | Pinned experiment contracts, search, ledger and reproduction | Offline engine / deterministic pilot |
| M5 · Research Laboratory | Source store, claim ledger and scientific reproduction | Planned |
| M6 · Continuous Optimization | Advanced search and controlled self-improvement | Planned |

Progress is measured by accepted deliverables, independently reviewed commits and release gates, not estimated percentages. See the [master tracker](https://github.com/reverez/Athena/issues/29) for the live queue.

## Documentation

| Read for | Start here |
|:--|:--|
| Project and status | [Charter](docs/charter.md) · [Status](docs/status.md) · [Release readiness](docs/release-readiness.md) |
| Architecture | [Architecture](docs/architecture.md) · [Runtime interfaces](docs/runtime-interfaces.md) · [Target design](docs/strategy/target-architecture.md) |
| Running Athena | [User guide](docs/user-guide.md) · [Operations](docs/operations.md) · [Safety policy](docs/safety-policy.md) |
| Scientific evidence | [Evaluation](docs/evaluation.md) · [Evidence](docs/evidence.md) · [Reproducibility](docs/reproducibility.md) |
| Research programme | [Research atlas](docs/research.md) · [Optimisation](docs/research/architecture-optimisation/README.md) · [Model ecosystem](docs/model-ecosystem/README.md) |
| Development | [Git workflow](docs/git-workflow.md) · [Contributing](docs/contributing.md) · [Agent instructions](AGENTS.md) |
| Decisions and plans | [ADR register](docs/decisions/README.md) · [Ideas](docs/ideas/README.md) · [Roadmap](docs/roadmap.md) · [Strategy](docs/strategy/README.md) |
| Full index | [Documentation index](docs/README.md) · [Integration research](docs/integrations/README.md) · [Templates](docs/templates/README.md) |

## Contributing and governance

Development uses isolated topic branches, explicit issue ownership, reviewable PRs, exact-head CI and recorded acceptance evidence. Read [AGENTS.md](AGENTS.md) and [Git workflow](docs/git-workflow.md) before editing. Preserve shared-file changes, existing approvals, receipts and negative results. Live inference, merges and releases are controlled by the project owner.

## Licence

No licence has been chosen for Athena; all rights are reserved by the owner. Third-party components retain their respective licences. Model weights and runtime binaries are not redistributed by this repository. See [licensing](docs/licensing.md).

---

<div align="center">

**ATHENA** · Wisdom through evidence · Local systems research

[Master tracker](https://github.com/reverez/Athena/issues/29) · [Documentation](docs/README.md) · [Manifest](manifest.json) · [Benchmarks](benchmarks/)

</div>
