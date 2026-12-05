# Proposed five-tier model ecosystem

Status: proposed; does not supersede ADR-002, ADR-003 or ADR-006. Current implementation is a two-model sequential verified prototype. No new deployment, concurrent residency or default model change is established.

| Tier | Proposed function | Candidates |
|---|---|---|
| 0 | Deterministic file/search/AST/JSON/math/test/static checks | Conventional code |
| 1 | Cheap executive controller; task classification and tool/routing decisions | LFM3-1.7B |
| 2 | Fast domain specialist, bounded code/extraction | Gemma E4B control, MiMo 9B, Qwen3.5-9B, LFM2.5-8B |
| 3 | Everyday advanced reasoning, repo work, research and writing | Qwen3.6-35B-A3B, Gemma 26B-A4B |
| 4 | Expensive deep escalation when marginal quality warrants it | Existing Flash-Next IQ3_XXS |

The logical tier count is not a requirement to load five models or always cascade through each. Deterministic checks and independent acceptance apply throughout; a model cannot grant permissions or independently certify its own result. Direct routing to an appropriate model may save retries; stop safely on insufficient evidence. A user-facing general answer may need source grounding and explicit uncertainty instead of a finite test oracle.

## Proposed admission and cost policy
Model registry and backend adapters should expose measured capabilities, tool format, memory/VRAM budgets, context limits, warmness, load/switch cost, quality by task family. Admission must reserve OS, agent, KV/state, CUDA and temporary buffers, not just weight file sizes. Current machine has 31.43 GiB usable host RAM and ~7.96 GiB dedicated VRAM; do not add them as a simple guaranteed capacity. A CPU-resident controller could contend with expert workers and reduce host cache. Test coexistence only after separate baseline, explicit safe headroom and bounded experiment. Keep existing no-overlap baseline until verified. No WSL, cloud fallback, expert pruning, unreviewed code or permission bypass.

Choose minimum expected wall time to verified result under quality and resource constraints. Compare load, prefill, decode, verification, probability of failure, retry/escalation and switching costs; avoid counting the same costs twice. Use held-out task family data rather than model self-confidence alone. Where verifier is incomplete, require review or abstain. Maintain atomic receipts and exclusive engine lifecycle before production.

## Alternatives to compare
A: LFM3 + 35B + Flash-Next.
B: LFM3 + fast coding specialist + 35B + Flash-Next.
C: LFM3 + 35B (Flash-Next retained as comparison, not necessarily default runtime).
D: existing Gemma + Flash-Next, improved routing and caching.
E: intermediate alone with deterministic workflow, no separate controller if its incremental value is absent.

Select smallest set on quality-adjusted latency/resource Pareto frontier. No model change until compatibility and paired held-out tasks show material benefit, quality stays above predefined task thresholds, failures retained and rollback documented. Compare no-model deterministic baseline where applicable. Retain existing verified weights and code; avoid parallel duplicate orchestration frameworks. Reference [current architecture](../architecture.md), [experiment plan](experiment-plan.md) and [decisions](../decisions/README.md).
