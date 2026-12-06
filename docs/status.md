# Current status

Snapshot: 2026-12-05 17:00, v0.1 supervised autonomous release. Latest phase: v0.1-supervised-autonomous-release. This is a historical checkpoint, not live machine state.

## Verified
Native InferSSD and Strata; verified full-expert Qwen IQ3_XXS; Gemma control; signed Strata engine registration; DFlash2; local Hermes API and terminal canary; Gemma retrieval with 59,852 actual prompt tokens. Qwen 64K configured Hermes produced correct interval source but timed out. Direct Qwen repairs passed independent review/scoring at 4K and 64K. Gemma passed three bounded repairs after one retry. Restricted synthesis, fail-closed routing, live sequential escalation and two-task primary batching work.

## Latest results
2026-12-06 02:40-03:10 (phase `session-activity-p0-fix`): **P0 fix**: active sessions were stopped as "idle for 20.0 min" (interactive Hermes and long blocking requests never fed the idle timer; two sessions stopped mid-work). Idleness now combines engine-busy reads, registered clients with session-bound heartbeats (interactive Hermes, in-flight requests) and session.activity; supervisor, stop and lifetime still win. Interactive Hermes fails fast on a dead endpoint and prints local recovery steps; `hermeslab agent --continue` resumes the conversation. 37 offline checks; live: a 73 s request survived a 1-minute idle timeout and the session then unloaded by policy. See the [incident report](../reports/incident-20261206-interactive-idle-timeout.md).

2026-12-05 21:10-22:45 (phase `resource-accounting-and-readmission`): **resource directive**. Engine memory accounting in every session receipt and benchmark (engine working set, GPU dedicated/shared, IO; system drop split into engine and everything else), step-boundary RAM re-admission with hysteresis (fixed after a live test showed v1 would flap), Hermes gateway leftovers (~316 MiB for up to 600 s per step) now ended at step exit, matrix runner waits for no lease and no engine. 11-arm matrix: 0 warnings, 0 aborts; agent decode 5.3-6.0 t/s at 4 GiB/64K (shift-roster 3/4 in the matrix); short repair decode ~20 % faster at 4K/16K than 32K/64K (more GPU expert slots); DFlash2 +5 % only, because its draft model halves the expert cache; kv-grow is disabled by the engine in this configuration (rejected). The 10 t/s research target is not reached. See the [executive report](../reports/resource-optimisation-20261205.md).

2026-12-03 20:00–20:27 (phase `hot-expert-ram-tier-verified`): the engine's `--resident-budget-gib` with `--mmap-experts` keeps the hottest experts page-locked in RAM and reads the rest of the file tier unbuffered. Repair prefill (~455 tokens) 44.8 s → 8.4–11.5 s; request 84 s → 41–52 s; decode 5.6–7.2 t/s, still SSD-bound on missed experts. The matched two-task primary batch took 38.6 s versus 156.3 s of primary requests (1442/1442), and a live routed escalation 60.0 s versus 166.6 s wall (721/721). Minimum available RAM improved (4.2–5.9 GiB at 6–8 GiB budgets). Pool workers 6 vs 10: no measurable effect. No CPU-pool stall in 12 launches. The drive does 3.2–3.5 GiB/s with 2 MiB unbuffered reads at QD≥4.

64K Hermes agent rerun with a 6 GiB budget (20:26–20:38): the agent fixed the task correctly (public 3/3, hidden 5/5, independent 1116/1116) and wrote a final report in 673 s. Hermes still exited 1 because the agent used its full 10-iteration budget, so the harness records `passed=false`. Effective output 4.71 t/s versus 1.71 before. Initial 4573-token prefill took 20 s versus ~103 s; incremental turns 6–9 s versus ~38 s. No stall and no blocked commands.

2026-12-05 14:38 (phase `hermes-64k-agent-completed`): the new `terminal-lean` prompt variant (same 10-turn cap, tools and approvals) with a 4 GiB budget gave the **first clean full Hermes agent pass** on this task with Qwen. It took 225.7 s of agent time, 3 requests, 199.4 s of request latency, 1116/1116 independent checks, and no stalls or blocked commands. Disk writes (1.5 + 2.4 GiB, system-wide) were higher than earlier runs; watch this. Single run.

2026-12-05 17:00–21:00: **requirement self-check** (opt-in `--self-check`) evaluated on two new held-out tasks (library-fines, ticket-quote). In both runs the first coding step was already fully correct (hidden 13/13, 15/15), so no benefit was shown; on ticket-quote a wrong model-written check produced a false alarm and the self-check cost ~70 min versus ~10 for the implementation. Redesigned: one attempt, changes kept only if everything passes, otherwise the verified pre-check code is delivered with warnings; made opt-in.

2026-12-05 16:20–17:00 (phase `v0.1-supervised-autonomous-release`): **operational v0.1**. One entry point (`hermeslab.ps1`) for readiness, supervised sessions (lease, admission, idle/lifetime limits), chat, Hermes agent, durable autonomous tasks (9 workflows, plan/supervised/autonomous modes, routing, bounded correction, escalation, cancel, recover, patch-only apply). 54 offline runtime tests; live Gemma and Qwen sessions, multi-file and doc tasks, live cancel and daemon-crash recovery all worked. New tasks shift-roster 1/1 and sensor-refactor 1/1 passed; the CLI parcel-ledger run passed visible tests but scored 11/13 on hidden checks. See [release readiness](release-readiness.md) and the [user guide](user-guide.md).

2026-12-05 15:15–15:45 (phase `r0-supervisor-and-multifile-pass`): hardware [safety policy](safety-policy.md) and resource supervisor in place (31 + 6 tests; telemetry, admission, receipts; raw storage queries forbidden after two crashes). Supervised lean rerun passed again (213.5 s, 0 warnings, 0.24 GiB writes, below the idle write rate), so the 14:38 write spike was background activity. **First original multi-file task (`parcel-ledger`, three modules, spec-driven) passed** through the full Hermes agent at 64K: hidden 13/13, 4 tool calls, 313 s, code reviewed. The 16:00 repeat failed hidden 11/13 (visible tests green; a cross-module error-message rule and no-space units missed), so the task stands at **1/2**. A PID-reuse hazard in launcher cleanup was found, fixed and verified live. The 64K admission overhead estimate was raised to 6.0 GiB after a run used 5.98.

Previous checkpoint: one Qwen session completed compose-1 and compose-2 (71.625 and 84.688 s requests, 721/721 each, 156.313 s primary requests, 238.89 s supervised command, min available 2.84 GiB).

## Open blockers
| Issue | Evidence / next action |
|---|---|
| Real Qwen latency | Short prefill now 32–54 t/s with the RAM budget; decode 5.3–7.2 t/s, SSD-bound on missed experts; long-prompt prefill and decode-side I/O next |
| Lifecycle | Session reuse, switching, idle stop, cancel and crash recovery implemented and tested live (v0.1) |
| CPU pool stall | Seen once in the 64K Hermes run; not reproduced in 12 launches on 2026-12-03 20:06–20:27 |
| Memory pressure | Manual GPU slots aborted at 1.71 GiB; bounded cache experiments |
| Generalization | Held-out multi-file: 3/4 benchmark runs pass hidden checks (parcel-ledger 1/2, shift-roster 1/1, sensor-refactor 1/1); CLI parcel-ledger 11/13. Visible tests miss spec rules: add spec self-checks |
| Hardware telemetry | SSD and CPU temperature unavailable without admin/raw queries; supervisor records them as unavailable |
| Hermes integration | Original agent timed out; native file-tools option untested live |
| Long context | 64K configured is not 64K occupied; Qwen actual long input remains unverified |

Do not confuse candidate correctness with agent completion, warm repeated text with realistic coding, or finite checks with general intelligence. No claim of frontier parity. See [evidence](evidence.md) and [roadmap](roadmap.md).
