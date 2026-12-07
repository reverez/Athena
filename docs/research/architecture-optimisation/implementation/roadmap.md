# Phased roadmap (Deliverable G)

> **Implementation order (7 December 2026):** Follow the [foundation-first execution order](../../../strategy/foundation-first-execution-order.md) and [master tracker #29](https://github.com/reverez/Athena/issues/29). The original milestone, phase and package IDs below are retained for traceability; their numerical sequence is not a dispatch queue. Existing evidence, acceptance criteria and safety/owner gates remain unchanged.

Status: **proposed**. Each phase has an exit gate. A phase can start before the previous one fully ends when it touches different files, but **live inference work stays serial** (one lease). The order follows the [opportunity register](opportunity-register.md): config before code, measurement before building, safety in parallel with everything.

| Phase | Theme | Work (OPP / EXP) | Live inference? | Exit gate |
|---|---|---|---|---|
| 0 | Correctness, resource safety and cancellation (before any further inference optimisation) | Supervised-run safety layer (`scripts/supervised_run.py`, PR #1 review): fatal latched supervisor aborts, cancellation with process-tree containment and cleanup before lease release, admission re-checked before every launch, model identity against pinned records, status and exit-code semantics, A-B-A order and prompt/runtime hashes in receipts. Second review: proven engine cleanup (stop exceptions and missing evidence fail), harness exit codes judged with results, process-owning vs HTTP-only workers, and the durable recovery barrier in `hermeslab/lease.py` that blocks every `lease.acquire()` after unproven cleanup. Merged as an experimental baseline (de027b5). Remaining items, including the interactive Hermes idle-timeout defect: [Phase 0 work package](phase-0-work-package.md) (P0-1..P0-9). | Bounded, attended checks only (P0-1, P0-8) | `scripts/Test-SupervisedRun.py` and the full portable suite pass; every script that launches an engine uses the shared layer or has an equivalent tested path; P0-1 and P0-8 pass their live checks |
| 1 | Free wins in config | OPP-06 (`--plan` receipts), OPP-18 (Hermes local-only profile + egress assertion), OPP-20 (sandbox gap fixture) | One Gemma canary | Profile dump matches spec; zero non-loopback connections; fixture records the T0 gaps |
| 2 | Prefill and reuse | EXP-03 (prefill sweep, includes the cancelled Qwen3.6 run), EXP-02 (conversation cache, OPP-02), EXP-05 (prefix cache, OPP-07) | Yes, ~4–6 supervised runs | Accepted values for conversation-cache-mib and prefix caching written to the registry with receipts, or a recorded negative result |
| 3 | Engine tuning | EXP-01 (tuner, OPP-01), EXP-07 (draft-conf/vocab, OPP-12/04), EXP-06 (pcie-frac / pool-cores, OPP-13/03), EXP-09 (decode probe) | Yes, ~10 runs | Tuned preset beats today's by ≥ 10 % on a primary metric with the quality gate, or today's flags are kept with evidence |
| 4 | Traces and simulation | OPP-05 trace capture (EXP-04 step 1), OPP-16 simulator, OPP-17 verify-union measurement | 1–2 short runs, then offline | Simulator calibrated (±5 pp, ±20 %); a decision on whether caching policy is a lever; an upstream Strata issue filed if the union ratio is ≥ 2× |
| 5 | Broker and cost model | OPP-10 broker v0 (WP-07), then OPP-11 stage 1–2 | Canaries through the broker | WP-07 acceptance; every Hermes and runner request flows through the broker; cost-model inputs logged |
| 6 | Context and workflows | OPP-14 repo map (EXP-13 offline), OPP-19 Agentless-shaped repair, WP-02 spec checks | Held-out tasks | +20 pp recall@budget; hidden-check pass ≥ current at ≤ 1.5× wall time on 4 new held-out tasks |
| 7 | Sandbox tier up | OPP-21 MXC evaluation (download approval) → OPP-22 only if needed | No | All EXP-12 probes blocked under the new tier; tests pass; telemetry concern accepted or tier rejected |
| 8 | Optional engines and speculation | EXP-08 n-gram spec (OPP-08), EXP-10 Strata upgrade A/B, EXP-11 llama.cpp baseline (OPP-15), OPP-11 stage 3–4 | Yes | Each kept only with a ≥ 5 % gain and no regression; everything else recorded as negative |

**Phase 0 is a gate:** no Phase 2+ live run starts on a script that does not meet it.

**Dependencies:** OPP-07 depends on OPP-18 (a byte-stable prefix). OPP-11 depends on OPP-10. OPP-17 depends on OPP-05. OPP-19 depends on OPP-14 and WP-02. Phase 7 is independent and can run any time no inference is needed.

**What this changes in the existing backlog ([strategy/backlog.md](../../../strategy/backlog.md)):**
- WP-01 grows into OPP-18.
- WP-07 is confirmed and specified by OPP-10.
- WP-09 is split into OPP-20/21/22.
- WP-11 (Optuna) moves behind OPP-01, because Strata's own tuner comes first.
- WP-12 is informed by OPP-14/19.
