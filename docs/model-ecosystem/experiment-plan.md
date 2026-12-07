# Model ecosystem evaluation plan (proposed)

> **Implementation order (7 December 2026):** Follow the [foundation-first execution order](../strategy/foundation-first-execution-order.md) and [master tracker #29](https://github.com/reverez/Athena/issues/29). The original milestone, phase and package IDs below are retained for traceability; their numerical sequence is not a dispatch queue. Existing evidence, acceptance criteria and safety/owner gates remain unchanged.

Integrate under existing M1 performance and M3 intelligence workstreams. Do not renumber roadmap. Preserve current native Strata tuning and baseline controls. Use [RIEF methodology](../evaluation.md).

## MS0: compatibility and resource inventory — read-only first
For LFM3 and Qwen3.6 35B first, then MiMo/LFM2.5/Gemma26: exact model revision, official/third-party quant artifact and hashes, license, tensor architecture, Windows native backend/version, supported tool parser/chat template, context/KV/recurrent state, GPU offload and CPU requirements. Prefer maintained native backend; do not modify Strata unnecessarily. Inspect available RAM/VRAM/disk and leave reserve. Compare file sizes versus actual runtime allocations. No download or launch is approved by documentation.

## MS1: controller pilot
After authorization and compatibility, compare LFM3 Q4 vs Gemma control, optionally LFM2.5-2.6B/Qwen3.5-4B. Test schema validity, correct tool and argument selection, multi-step errors, missing info, refusal to exceed permissions, routing false accepts and unnecessary escalations, tool-output injection resistance. Include deterministic no-model baseline. Test CPU solo first; only later measure coexistence and impact on main model. Fail closed on unsafe permission/routing behavior. Use fixed held-out task split and enough trials to report counts and uncertainty; do not promote based on published scores alone.

## MS2: intermediate challenger
Qwen3.6-35B-A3B UD-IQ4_NL (~18 GB listed) first if native compatible and resource admission passes. Compare Gemma26 only after value/budget gate. Test cold/warm load, actual resident bytes, pagefile and physical I/O, prompt and decode, same bounded repairs plus original multi-file tasks, long-context and reasoning. Compare against both installed models. Target repeated verified task latency materially better than Flash-Next with no unacceptable drop on predefined difficult cases; preserve primary fallback. Quant choice and numerical threshold are provisional, set before run; no silent expert pruning.

## MS3: fast specialists
MiMo9B vs Qwen3.5-9B base, Gemma E4B and LFM2.5-8B if justified. Same task family, prompt budget, verifier, comparable context/quant and actual chat template. Measure first-attempt and final success, verbosity/tokens, tool calls, timeout recovery, memory and wall. Eliminate dominated models rather than keeping redundant tiers.

## MS4: marginal large-model value and routing
Use hard held-out tasks that distinguish capabilities. Compare intermediate alone, current Qwen alone, deterministic + specialist, and routed variants including switching/retry overhead. Track where Flash-Next produces a verified improvement. Establish session lease, bounded model reuse, capacity admission, cancellation and recovery before multi-engine integration. Choose smallest nondominated ecosystem via ADR; retain verified fallback and rollback. No production change from research alone.

## Benchmark families
A raw inference: input 256/1024/4096/8192/16384/32768 where safe, output 128/512/1024; cold/warm, TTFT, context, throughput, resource and thermal metrics.
B tools/control: JSON schema, tool selection, argument accuracy, safe boundaries, error recovery, escalation decisions and counterexamples.
C bounded programming: existing interval/topology/rolling repairs + algorithms, API, tests, refactor, invariants.
D original held-out repository tasks: multi-file repair, migration, contracts, dependency changes, navigation, hidden tests and regression.
E reasoning: mathematics, formal reasoning, system design, scientific and research synthesis, long-context evidence integration.
F full agent work: issue -> verified patch; validated document; research organization; multi-stage local workflow. Compare completed tasks and failed/timed-out tasks, not intermediate candidates.

## Telemetry extension
Per run: unique ID/time, model/revision/quant/hash, backend/version/commit, actual flags, chat template/parser, configured/occupied context, sampling/reasoning/seed, hardware, cold/warm/load/switch, input/cached/reasoning/output tokens, TTFT/prefill/decode/request/full wall, tool calls and failures, retries/escalation, RAM/VRAM peak and available, pagefile and physical read/write bytes, CPU/GPU utilization/temp, oracle/version/checks, task success, failure category, cleanup. Unknown fields explicitly unavailable. Distinguish raw physical bytes and engine logical reads. Derived: verified tasks/hour, median/P95 time (sample sizes reported), first/final success, tokens/requests per success, tool validity, false accepts, unnecessary escalation, resources per verified task.

Optional exploratory score from handoff: complex correctness 25%, multi-file engineering 20%, tool reliability 15%, full latency 15%, long context 10%, recovery 5%, memory 5%, storage/stability 5%. Do not aggregate until scale, normalization, task weights and sample counts are predefined; correctness, permissions, resource safety are hard gates. Prefer per-domain results and Pareto tradeoffs.

## Exit
Verified source provenance and compatibility, matched local benchmark receipts, safe memory/storage behavior, candidate model role justified by observed task family, measured incremental value vs existing system, no unsupported architecture promotion. Record failures and revise direction via ADR.
