# Evaluation and RIEF

## Metrics and quality
Optimize independently verified work per elapsed time. Decode rate is generated tokens / decode seconds. Effective request throughput is output tokens / summed request seconds, excluding outside-request time. Full task wall time includes startup, retries, tools, checks, switching and recovery. Track TTFT, prefill, cache reuse, output reasoning tokens, decode, model load/cleanup separately. Report accepted tasks, not merely generated candidates or checks.

| Level | Capability | Acceptance evidence |
|---|---|---|
| L0 | Atomic transformations | Exact oracle |
| L1 | Single-step reasoning | Exact answer |
| L2 | Multiple dependent steps | Independent reference |
| L3 | Composition | Generated cases and invariants |
| L4 | Tool-mediated task | Logs, state, completed acceptance |
| L5 | Multi-file engineering | Public and hidden tests, contracts |
| L6 | Autonomous projects | Milestones, recovery, reproducibility |
| L7 | Novel incomplete information | Source-grounded outcome, uncertainty and review |

Use original procedural tasks; never AstraFlow. Maintain dev, validation and held-out seeds, explicit contracts, dependency graphs, independent oracle versions and diagnostic failures. Current tests cover bounded early levels, not L5–L7 proof. A thousand inputs to one function are not a thousand engineering tasks.

## Controlled experiment protocol
1. Predeclare hypothesis, fixed workload, baseline, one changed variable, quality threshold, resource abort conditions.
2. Pin model/revision/quant, engine, flags, input bytes, seed/temperature, actual context occupancy, output cap, KV and drafting. Record any unavoidable difference.
3. Separate cold/warm/sustained runs, multiple repeats and comparable thermal/RAM conditions.
4. Capture exact input/cache/output tokens, TTFT, prefill, decode, request, full wall, finish reasons and retries.
5. Capture available RAM, working set, VRAM, utilization, temperature, physical SSD reads/writes and time window. Logical expert reads and mapped-file page faults do not equal pagefile or physical disk traffic.
6. Independently verify outputs; preserve failures and timeouts. If semantic settings change, assess quality before promotion.
7. Save raw logs, effective arguments and verification receipt. Report sample count, median/range, confounds and cleanup. Do not cherry-pick.

## Existing benchmark families
API arithmetic/JSON/tools; seeded arithmetic; exact retrieval (Gemma 59,852 input tokens); restricted expression/statement synthesis; interval/topology/rolling-window repair; full Hermes interval repair; sequential and batched escalation. See [evidence](evidence.md). Manual review and exact-byte hash pinning precede unrestricted Python scoring. Restricted AST interpreters cannot execute arbitrary generated code.

## Next original engineering benchmark (proposed)
Generate disposable multi-file repositories with explicit interfaces, planted interacting bugs, public failing tests and independent hidden tests. Include data parsing, dependency ordering, state transitions, error handling and mutation invariants. Score changed-file scope, complete acceptance, regressions, tool turns, wall time and recovery. Keep hidden tests outside candidate workspace; expose only a designated counterexample per retry. Compare specialist-only, primary-only, routed, deterministic workflow and full Hermes on same held-out split. Test an intermediate model only if measured gap warrants it. Unrestricted execution requires review or approved independently validated isolation.

## Context and endurance
Configured context is distinct from occupied input. Increase actual occupancy (4K, 16K, 32K, 64K) with retrieval at varied positions, multiple facts, composition and continuation. Gate on correctness/resource headroom. After stable realistic tasks, bounded 2h then 8h endurance; measure thermal degradation and storage traffic. Do not claim long-context reasoning from a single needle test.
