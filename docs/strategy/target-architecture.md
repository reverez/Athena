# Target architecture

Status: **proposed**. Implemented behaviour is defined by the code, [architecture](../architecture.md) and [runtime interfaces](../runtime-interfaces.md). This document separates *implemented* (I), *partially implemented* (P) and *target* (T).

## Layers
```
USER (CLI hermeslab.ps1 · Hermes TUI/agent · later: unified workspace)
  │
L2 HERMES EXECUTIVE ── memory · skills · goals · Kanban · delegation · checkpoints   [Hermes, installed]
  │       (Hermes-Lab workflows exposed as skills / commands)
L3 WORKFLOWS ── Build · Engineer · Research · Experiment · Optimize · Productivity     [hermeslab/workflows.py P]
  │
L4 WORKERS ── Hermes subagents · optional coding worker · deterministic tools · evaluators · Optuna
  │                      │                                    │
  │                (inference)                         (no inference: run directly,
  │                      │                              sandboxed, resource-bounded)
L6 INFERENCE BROKER ── one loopback endpoint · queue · priority · model switch · admission   [session.py/daemon.py P]
  │
L7 NATIVE RUNTIME ── Strata · InferSSD · lease · supervisor · ownership · engine lifecycle      [I]
  │
HARDWARE

L5 VERIFICATION (cross-cutting) ── acceptance commands · hidden checks · review boundary · receipts   [runner.py + scripts P]
```
Adjustment to the handoff diagram: **verification is a cross-cutting service** called by L3 and L4, not a layer every call passes through. **Deterministic workers bypass the broker.** The broker governs inference only.

## Layer status
| Layer | Implemented today | Target |
|---|---|---|
| L1 Interaction | `hermeslab.ps1` CLI; Hermes interactive `agent` (I) | Hermes as main surface; progress, approvals and deliverables visible from one place |
| L2 Executive | Hermes used per step, one-shot; hermeslab planner/runner does decomposition (I) | Hermes owns goals/memory/delegation; Hermes-Lab exposes workflows as skills (ADR-015/016) |
| L3 Workflows | 9 templates, modes plan/supervised/autonomous, bounded correction, escalation (I) | Mode-specific workflows ([workflows](workflows.md)) with spec- and experiment-contracts |
| L4 Workers | Hermes one-shot, deterministic inspect/verify/deliver (I) | + one optional coding worker after trial, Optuna, evaluators |
| L5 Verification | acceptance commands in job object; hidden checks in benchmarks; reviewed hash-pinned scoring (I) | Shared verifier service: spec-derived checks, independent evaluators, evidence ledger |
| L6 Broker | single session daemon; router chooses specialist/Qwen by step kind and loaded model (P) | Proxy endpoint with queue, priorities, switch-cost-aware routing, batching, context budget |
| L7 Runtime | lease, admission, supervisor, ownership, Strata/InferSSD (I) | + additional validated backends (e.g. llama.cpp-class for an intermediate model) after ADR |

## Inference broker (proposed ADR-019)
- **One authority.** Every model call from Hermes, workers, evaluators or frameworks goes to the broker's loopback endpoint. No component may launch an engine. The existing lease stays the single lock. The launcher already refuses overlapping engines.
- **Responsibilities:** model registry and capabilities (`config/model-registry.json`), queue with priorities (interactive > task > background experiment), switch-cost-aware routing (load time, warmness, RAM admission), request batching where the engine supports it, per-request context budget, and receipts.
- **Minimal first step:** a thin OpenAI-compatible proxy in front of the current session. It enforces single in-flight (or engine-supported) concurrency, tags requests with task/step IDs, and refuses when no session is ready. Today Hermes points at the engine port directly. Point it at the proxy instead.

## Logical concurrency (proposed ADR-020)
Many logical agents (architect, editor, researcher, evaluator) can hold separate contexts and task states while **sharing one engine sequentially**. Their deterministic work (tests, builds, indexing, evaluator runs) can overlap within the supervisor's CPU/RAM limits. Rules:
- No physical model concurrency beyond what the broker admits. Today that is one engine, one in-flight request.
- Prefer session/prefix reuse (IDEA-009) and model-affinity scheduling: batch all queued Qwen work before switching to Gemma (ADR-007 lineage).
- Hermes delegation runs with `max_concurrent_children: 1` until the broker measures that more helps.

## State ownership
| State | Owner | Store |
|---|---|---|
| Lease, session, engine processes | Hermes-Lab daemon | `state/lease.json`, `state/session.json` |
| Durable task, steps, events, deliverables | Hermes-Lab runner | `state/tasks/<id>/` |
| Conversation, memory, skills, Hermes goals/Kanban (if adopted) | Hermes profile | isolated `HERMES_HOME` |
| Experiment ledger, candidates, evaluator receipts | Hermes-Lab experiment manager (target) | `experiments/<id>/` (extends receipt format) |
| Acceptance verdicts | Hermes-Lab verifier | task / experiment receipts |
| Manifest, journal | implementation agent (append-coordinated) | `manifest.json`, `reports/` |

A task must never have two authorities for its status. If Hermes Kanban is adopted for a project, Hermes-Lab tasks are cards' *execution units* and Hermes-Lab acceptance writes the card's verdict. Kanban's own completion does not count as acceptance.

## Security and execution isolation
**Threat model.** Generated code and third-party tools are untrusted. Plausible failures: destructive commands outside the workspace, credential read or exfiltration, network calls, fork or memory bombs, evaluator tampering (metric gaming), writes to the source repo, persistence (scheduled tasks, startup entries), and supply-chain packages pulled by `pip`/`npm`. Unlikely but severe: a model-authored command that issues raw storage IOCTLs (crashed this machine twice). It belongs on the command deny list.

**What exists (I):** work on a disposable copy; Windows job object (memory, process count, kill-on-close, timeout); credential-free environment and dead proxy; explicit `apply`; ownership-verified termination; Hermes approvals intact.

**Gaps.** The job object limits resources, but not filesystem or network access. Git worktrees isolate *changes*, not privileges. Candidate Windows-native hardening, to evaluate in order of cost:
1. Run sandboxed commands under a **restricted token / low-integrity level** (deny writes outside the workspace, which needs workspace ACL labelling).
2. A dedicated **local low-privilege user** for execution (`CreateProcessWithLogonW`), ACL'd to the workspace only.
3. **Windows Firewall per-program rules** or an AppContainer for network denial. AppContainer is the strongest native option but more complex.
4. Windows Sandbox / Hyper-V is a VM and likely conflicts with ADR-001 for *inference*. It might be acceptable for *untrusted code execution only*, but that needs an explicit user decision.

**Permission tiers.** Plan-only < supervised (approvals per risky action) < bounded autonomous (workspace-only, no network, budgets, no apply) < high-risk (dependency install, network, apply to source: explicit approval) < external deployment (always explicit, per action). Agents never expand their own tier. Evaluators and acceptance files are read-only to candidates, and their hashes are recorded before and after each run.
