# Athena

Athena is a local-first autonomous engineering and research platform designed to deliver high-productivity software development, computational experimentation and technical workflows on consumer hardware. It combines resource-aware local inference, persistent agent orchestration, specialized open-source tools and independent verification to execute complex technical objectives without cloud inference quotas.

The aim is practical productivity comparable to frontier coding agents on **defined, measured technical workloads** — not unrestricted general intelligence.

> **Current maturity:** v0.1, a supervised research prototype (snapshot 2026-12-05). Not production-ready and not equivalent to Claude Opus or Codex. See [status](docs/status.md) and [release readiness](docs/release-readiness.md) for what is actually verified.

## Athena and Hermes-Lab

Athena is the overall platform. **Hermes-Lab** is its first operational layer and still the name of the local directory, the `hermeslab` Python package and the `hermeslab.ps1` entry point; renaming those is a separate, later migration so running sessions, runtime paths and model references keep working. **Hermes Agent** is the proposed primary executive agent (conversation, memory, delegation, skills, tool execution).

## What works today (verified, v0.1)

- Native Windows local inference through [Strata](https://github.com/Niko1221/Strata) and [InferSSD](https://github.com/wici-ai/inferssd): Qwen3.8-Flash-Next IQ3_XXS with all experts (SSD-streamed MoE, hot experts pinned in RAM) as primary, Gemma 4 E4B as specialist.
- One entry point, `hermeslab.ps1`: readiness check, supervised model sessions (lease, RAM admission, idle and lifetime limits), chat, Hermes's interactive agent on the local model.
- Durable autonomous tasks: 9 workflow templates, plan/supervised/autonomous modes, routing, bounded correction, specialist→primary escalation, cancel, crash recovery, patch-only apply.
- Hardware safety supervisor: telemetry, admission control and receipts for every session.
- Independent verification: deterministic quality gates, hidden checks and partial-fix mutants for original held-out multi-file tasks.

Measured limits: Qwen decode 2–7 tokens/s (SSD-bound); agent coding tasks take minutes; held-out multi-file tasks pass hidden checks in 3 of 4 benchmark runs. Details in [evidence](docs/evidence.md).

## Proposed capabilities (not implemented)

Specification-driven software creation, repository maintenance and refactoring, autonomous technical research, scientific experimentation and simulation, continuous optimisation loops and long-horizon project execution. Candidate integrations under study include GitHub Spec Kit, Pi, Aider, Autoresearch, AIDE, OpenEvolve and AI-Scientist-style workflows — see [integrations](docs/integrations/README.md) and [strategy](docs/strategy/README.md). None of these is integrated yet.

## Architecture (high level)

```
user objective ─► hermeslab CLI / daemon ─► task engine (workflows, routing, correction, escalation)
                         │                         │
                 resource supervisor       sandboxed tools + deterministic verifiers
                 (lease, RAM admission,            │
                  telemetry, receipts)     local OpenAI-compatible model server
                                           (Strata: Qwen primary │ InferSSD: Gemma specialist)
```

Full description: [architecture](docs/architecture.md), [runtime interfaces](docs/runtime-interfaces.md), [target architecture](docs/strategy/target-architecture.md).

## Requirements and policy

- **Native Windows 11 only.** No WSL, Linux containers or Docker.
- **Local-only inference.** Loopback servers only; no cloud fallback.
- Reference machine: Intel Core Ultra 9 285H, 32 GB RAM, RTX 5070 Laptop (8 GB), fast NVMe SSD with ~80 GB free for the Qwen weights. Other hardware is untested.
- Models are used whole: no expert pruning, no duplicate copies of weights.

## Getting started (development)

1. Clone the repository. Model weights and inference runtimes are **not** in Git.
2. Fetch runtimes and models with the recorded revisions and hashes: see [reproducibility](docs/reproducibility.md) and [operations](docs/operations.md).
3. Offline checks that need no model (Python 3.12 + `psutil`):

   ```powershell
   python -B scripts/Test-HermesLabRuntime.py
   python -B scripts/Test-MultiFileTask.py --task all
   ```

4. With models installed: `.\hermeslab.ps1 status`, then the [user guide](docs/user-guide.md).

## Safety

A hardware [safety policy](docs/safety-policy.md) and resource supervisor bound every inference session. Generated code runs on workspace copies with time and memory limits; applying changes is explicit. Approvals are never weakened. Raw storage queries are forbidden after two recorded crashes.

## Documentation

- [Documentation index](docs/README.md)
- [Project charter](docs/charter.md) and [current status](docs/status.md)
- [Architecture](docs/architecture.md) and [operations manual](docs/operations.md)
- [Evaluation](docs/evaluation.md) and [evidence index](docs/evidence.md)
- [Research atlas](docs/research.md) and [adaptive roadmap](docs/roadmap.md)
- [Decision register](docs/decisions/README.md) and [ideas backlog](docs/ideas/README.md)
- [Development workflow](docs/contributing.md) and [templates](docs/templates/README.md)
- [Git and multi-agent workflow](docs/git-workflow.md), [reproducibility](docs/reproducibility.md) and [licensing](docs/licensing.md)

Authoritative recorded state: [manifest.json](manifest.json), [development journal](reports/development-journal.md), [experiment receipts](experiments/) and [benchmarks](benchmarks/). Read live state before modifying or starting inference.

## Contributing

Several Claude and Codex sessions develop Athena in parallel. Read [AGENTS.md](AGENTS.md), [contributing](docs/contributing.md) and the [Git workflow](docs/git-workflow.md) (branches, worktrees, commit and PR conventions) first.

## Roadmap

Milestones M1–M6 run from realistic performance and stability through lifecycle, held-out intelligence, long context, Hermes integration and growth: [roadmap](docs/roadmap.md). The Athena-level milestone proposal (Operational Alpha → Continuous Optimization) is mapped onto it in the [Git workflow](docs/git-workflow.md#milestones).

## Licence

No licence has been chosen yet; all rights reserved by the owner. Third-party components keep their own licences — see [licensing](docs/licensing.md).
