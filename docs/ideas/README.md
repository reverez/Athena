# Ideas and hypothesis backlog

Expandable research queue, not a mandatory implementation list. States: proposed, research, trial, validated, rejected, deferred, superseded. Rank by impact, confidence, effort, risk and independent evidence.

| ID | Hypothesis | State | Smallest discriminating experiment |
|---|---|---|---|
| IDEA-001 | Fewer/pinned CPU workers reduce latency/stalls | Proposed P0 | 10 vs 6, fixed prompt and weights |
| IDEA-002 | Prefill overlap improves short-prompt latency | Proposed P0 | Same tokens, one setting |
| IDEA-003 | Partial RAM hot tier improves locality | Research P0 | Inspect IQ3_XXS support, bounded physical I/O trial |
| IDEA-004 | Qwen-tin mechanisms port natively | Research | Map I/O and cache primitives, prototype one |
| IDEA-005 | DFlash2 benefits real coding | Trial needed | Matched suffix vs DFlash2 |
| IDEA-006 | Batched lifecycle saves useful-work time | Prototype verified | Matched separate launches vs batch |
| IDEA-007 | Compact workflows improve quality-adjusted latency | Bounded evidence | Held-out multi-file comparison |
| IDEA-008 | Intermediate 20–35B tier dominates some Qwen tasks | Proposed | Test after measured quality gap and disk budget |
| IDEA-009 | Persistent session/prefix cache reduces prefill | Proposed | Same-prefix multi-turn A/B |
| IDEA-010 | Native file tools avoid redundant shell turns | Implemented, live untested | Same Hermes fixture and cap |
| IDEA-011 | Complexity-aware routing avoids unnecessary retries | Proposed | Cost-sensitive held-out routing labels |
| IDEA-012 | Task DAG with deterministic batches | Proposed | Dependency/rollback tests |
| IDEA-013 | Shorter thinking derivative preserves quality | Research | Swift compatibility and quality comparison |
| IDEA-014 | Exclusive Windows session lease avoids races | Proposed | Concurrent admission/stale-owner simulation |

Use [templates](../templates/README.md). Trace idea -> experiment -> decision -> roadmap; preserve rejected proposals and revival conditions.

## Negative evidence and constraints
InferSSD larger cache failed to improve 51-token sequence. Manual Strata cache increase slowed warmup and aborted. Always-Qwen is inefficient on the verified small repairs. Full resident arena exceeds available RAM. Expert pruning, WSL inference and cloud fallback violate current scope. Restricted arithmetic alone does not establish general engineering ability. These are constraints or results, not bans on investigating a materially different method.

## Model ecosystem research extensions

| ID | Hypothesis | State | First discriminating test |
|---|---|---|---|
| IDEA-015 | LFM3-1.7B improves lightweight tool routing over Gemma and deterministic baseline | Proposed | Native compatibility then held-out controller/tool tests |
| IDEA-016 | Qwen3.6-35B-A3B can replace the large model as everyday default without unacceptable quality loss | Proposed; extends IDEA-008 | Measure physical residency and matched repository tasks |
| IDEA-017 | MiMo distillation or Liquid efficient MoE improves specialist productivity | Proposed | Compare with base 9B and Gemma on real task success, tokens and time |
| IDEA-018 | CPU-resident controller can coexist without harming primary inference | Proposed | Separate baselines, approved bounded coexistence and contention test |

See [model ecosystem research](../model-ecosystem/README.md). These are unvalidated proposals, not deployment decisions.

## Strategic workstream ideas (2026-12-05)

Source: [strategy](../strategy/README.md), [atlas](../integrations/ecosystem-atlas.md). Work packages are in the [backlog](../strategy/backlog.md).

| ID | Hypothesis | State | Smallest discriminating experiment |
|---|---|---|---|
| IDEA-019 | Spec-derived, verifier-held checks close visible-test vs spec gaps | Proposed | Generate checks from parcel-ledger spec; do they catch the two known misses? (WP-02) |
| IDEA-020 | Spec Kit templates improve Build-mode success without exceeding the context budget on local models | Proposed | Scratch `specify init --integration hermes`, one small build (WP-03) |
| IDEA-021 | Hermes worktree-isolated delegation gives CAID-style gains for weaker local models even when run sequentially | Proposed | Two-subtask fixture, then paired held-out task (WP-08) |
| IDEA-022 | Autoresearch-style keep/discard loop finds verified improvements cheaply on Hermes-Lab's own code | Proposed | Stub-proposer offline test, then one hot-path target (WP-05) |
| IDEA-023 | Optuna finds better Strata flags in fewer supervised runs than manual one-variable trials | Proposed | Same budget vs P0-01/02 results (WP-11) |
| IDEA-024 | An architect/editor split (Aider or Hermes delegation) cuts edit failures for small editor models | Proposed, conditional | Only if edit application is a top failure cause (WP-12) |
| IDEA-025 | Viewer/editor subagents (SWE-Edit pattern) reduce main-context tokens and prefill time on Qwen | Proposed | Same task, measure prompt tokens and prefill seconds |

Local finding 2026-12-05 (level B, source read): installed Strata 0.2.24 contains a Qwen3.6-35B-A3B engine path and InferSSD's catalog lists its UD-Q4_K_XL GGUF. IDEA-016's compatibility step is therefore largely answered pending an authorised download.
