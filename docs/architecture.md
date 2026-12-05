# Architecture and contracts

## Current implementation
Hermes supplies local interaction and native tools in isolated experimental profiles. Direct benchmark workflows bypass full agent prompting to collect deterministic context, request candidate source, verify independently and retry/escalate only when necessary. The current lab is a collection of supervised scripts, not a unified production service.

~~~
Task contract -> deterministic context -> local model adapter
    ^                                         |
    |                                    candidate
    |                                         v
    +-- counterexample / escalation <-- independent verifier
                                              |
                                  persistent accepted receipt
~~~

## Runtime and model layers
InferSSD 261203.454 (native CUDA/IoRing): Gemma control and legacy Qwen baseline. Strata 0.2.24 control / 0.1.72 CUDA13 engine: Qwen primary, derived expert pack, mmap low-RAM mode, automatic GPU placement, DFlash2. Hermes native agent v0.23.5+2511.g1bd4a91: custom local endpoint and isolated homes; production integration pending.

Primary Qwen3.8-Flash-Next GSQ-RCO IQ3_XXS: 125B language transformer, 51B n-gram embedding, optional 4B MTP (~180B nominal, ~176B without MTP); ~6B active language parameters, 48 layers, 512 routed experts/layer, 10 routed plus shared. Installed first-shard GGUF header confirms 48 layers, 144 routed tensors, axis 512 and 10 used. Both source shards total 75,839,998,528 bytes, verified. Gemma 4 E4B QAT Q4_0 is 5,154,941,280 bytes and verified. DFlash2 selector pack already exists. See [integrity receipt](../config/qwen-verification.json), [header](../config/qwen-shard-1-header.json), [manifest](../manifest.json).

## Memory model
8,151 MiB dedicated VRAM must hold dense weights, hot experts, KV and runtime/draft buffers. Strata experts.bin is 42,912,972,800 bytes, derived automatically from source. The stock IQ3_XXS mmap route relies on OS file cache; resident host tier was zero in measured coding logs. Logical expert reads are not physical disk bytes. A 12 GiB working-set cap is a bounded baseline, not a universal optimum. Manual slots (requested 720, actual 951 vs auto 574) slowed warm-up and triggered watchdog. Do not force full residency. Proposed hierarchy: GPU hot tier, bounded dedicated host hot tier, SSD cold experts plus predictive prefetch; not yet implemented for current model.

## Component map
| Script | Responsibility |
|---|---|
| repair_routing.py | Job transitions, digest/count validation, atomic save |
| restricted_statements.py | Bounded loop-free integer AST interpretation |
| Test-RiefVerifiedProgram.py | Seeded contracts, oracles, one feedback retry |
| Test-RiefRepairSuite.py / Score-ReviewedRepairSuite.py | Generate candidates, review exact bytes, independent scoring |
| Invoke-ControlRepairSuite.py | Supervised Gemma lifecycle |
| Invoke-StrataThroughput.py | Supervised Qwen suites, memory cap, watchdog |
| Invoke-RoutedProgram.py / Resume-RiefPrimary.py | Live sequential escalation and independent replay |
| Plan-RiefRoutingBatch.py / Resume-RiefPrimaryBatch.py | Replay, select, execute multiple primary jobs in one session |

## Routing contract
SPECIALIST -> REVIEW -> ACCEPTED on all checks; first failed specialist with counterexample -> RETRY -> REVIEW -> ACCEPTED or PRIMARY; primary -> REVIEW -> ACCEPTED or STOPPED. Invalid/missing evidence cannot be accepted. Primary replay regenerates original tasks/oracles and checks recorded scores; fresh inputs supplement verification. Batch supports 1–3 selected jobs, atomic receipts after each, stops on runtime error, defers unselected work. Older suite missing language field uses validated planner metadata. General durable resume, queue lease, concurrency control and automatic production Hermes routing are still proposed.

## Trust and lifecycle
Generated source is untrusted. Restricted interpreter enforces source/AST/step/numeric bounds and permits only a small arithmetic language. It is not a Python sandbox. Arbitrary reviewed code requires exact-byte digest before scoring. Hash identity does not prove safety. Preserve approval protections and use local endpoints. Port checks and existing process ownership are not a complete cross-process lock.

## Target interfaces (proposed)
TaskSpec: stable ID, domain, inputs, acceptance, allowed tools/risk/budget. ModelCapability: revision, quant, context/tool support, measured cost/quality. ExecutionReceipt: job/attempt, token counts, timing, hashes, raw evidence. VerificationResult: oracle version, digest, counts, limitations, counterexample. SessionLease: engine owner, memory reservation, health, deadline, cleanup. Hermes should own goals, context and approval; workflow registry handles deterministic operations; scheduler owns leases and batch routing; verifier owns acceptance. Introduce incrementally with compatibility tests and ADRs.

## Alternative architecture — proposed 2026-12-03

The [model ecosystem proposal](model-ecosystem/architecture-proposal.md) considers deterministic execution, lightweight controller, fast specialist, intermediate reasoning and expensive deep escalation. It supplements, not supersedes, the implemented two-model routing architecture. Default engine changes and concurrent residency require independent comparison and admission validation.
