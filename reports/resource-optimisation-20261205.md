# Resource allocation and inference optimisation: executive report (2026-12-05)

Scope: the ATHENA resource directive, Hermes-Lab only. No OS, service, driver or system-wide changes; no
unrelated process was terminated (WSL shutdowns and closing Steam were separate, explicit user
authorisations earlier in the day). Model: Qwen Flash Next IQ3_XXS (all experts) on Strata 0.2.24 /
engine 0.1.72. Every number below is from one run unless stated; treat single runs as indications.

## 1. Root causes (evidence)

| # | Cause | Evidence |
|---|---|---|
| R1 | Sessions stuck at the 1 GiB RAM budget for their whole life | Admission is decided once at start; the evening ticket-quote session started 0.14 GiB short of the 4 GiB threshold and stayed at 1 GiB for 80 min while memory later recovered. The engine cannot resize its RAM tier live (`--resident-budget-gib` is fixed at launch). |
| R2 | Decode and long prefill are SSD-bound | GPU expert-cache hit 16-23 % in decode across all 11 matrix arms; engine-reported reads 612-748 GiB per ~5-min agent task (includes OS file-cache hits); long prefill streams ~40 GB of experts per long turn (layer-major). |
| R3 | VRAM competition shrinks the GPU expert cache | Slots: 454 at 4K, 391 at 16K, 305-325 at 32K/64K; 680 with no draft model (DFlash2's draft model costs ~355 slots); 590 at 4K historically vs 454 today (other apps' VRAM). |
| R4 | Host RAM tier gets no lendable slots | Engine logs: lend coverage 0/N at every budget, including 8 GiB. |
| R5 | Orchestration leak | Every Hermes one-shot leaves a detached `gateway run --idle-exit` (~316-335 MiB) for up to 600 s after the step; the owner-cleanup ran only on timeout/cancel. |
| R6 | Lease without liveness | A dead lease holder can leave an orphaned engine; the matrix runner treated the lease as free (run 1 failed B-ram1 on a busy port, A arms skipped). |

## 2. Changes made

| Area | Change | Files |
|---|---|---|
| P0 accounting | `EngineMeter`: owned-engine working set, peak, private bytes, IO, per-process GPU dedicated/shared (PDH, no storage IOCTLs). Daemon telemetry samples, `receipt.json` `engine` + `memory_accounting` (system drop split into engine budget, engine non-budget, other processes/cache, prediction error). Same in `Invoke-StrataThroughput` `supervisor.json`. | scripts/resource_supervisor.py, hermeslab/daemon.py, scripts/Invoke-StrataThroughput.py |
| Adaptive budget (R1) | `readmit()` + `session.ensure(adapt=True)`: at task-step boundaries only (no request in flight), relaunch with a re-admitted tested budget. Upgrade needs 1 GiB hysteresis and >= 600 s session age; downgrade only if available RAM < reserve + margin (4.5 GiB) and a relaunch passes the 12 GiB start gate; unknown footprint = keep. Every decision logged to `state/readmission.jsonl`. | scripts/resource_supervisor.py, hermeslab/session.py, hermeslab/runner.py |
| Orchestration (R5) | After a normal step exit, the step's verified-owned leftover processes (the gateway) are terminated; `leftover_cleanup` with `rss_mib` recorded in the step outcome. | hermeslab/hermes.py |
| Benchmark safety (R6) | Matrix runner waits for no lease AND no running engine. | scripts/Run-ResourceMatrix.py |
| Tooling | `Analyze-EngineLogs.py` (read-only per-session engine metrics), `Run-ResourceMatrix.py` + plan (sequential arms, admission-gated, never forced). | scripts/, benchmarks/resource-matrix/ |

Tests: Test-ResourceSupervisor 45/45 (readmission 10 cases incl. the live flap case, accounting 2), Test-HermesLabRuntime 68/68 (incl. leftover-gateway test), `hermeslab selftest` all passed. Scorers and hidden checks unchanged.

## 3. Before / after

Matrix run 2 (experiments/resource-matrix-20261205-220100/matrix.json), 22:01-22:40, sequential, 0 supervisor warnings, 0 aborts, minimum available RAM >= 6.17 GiB in every arm.

Agent workload (Hermes multi-file `shift-roster`, 64K, q4_0 KV, 4 GiB budget, DFlash2):

| Arm | Hidden | Wall s | Decode t/s | Draft acc % | Turn overhead s | Hit % | Engine read GiB |
|---|---|---|---|---|---|---|---|
| A1 base | 12/12 pass | 362.9 | 5.29 | 86.3 | 6.05 | 17.2 | 748 |
| A2 kv-grow* | 12/12 pass | 305.0 | 5.59 | 88.4 | 6.39 | 17.6 | 646 |
| A3 kv-grow* | 11/12 fail | 275.4 | 5.98 | 89.2 | 6.17 | 16.0 | 612 |
| A4 base | 12/12 pass | 307.3 | 5.73 | 88.5 | 6.10 | 16.4 | 666 |

\* The engine reported `--kv-grow is off` for this configuration, so A1-A4 are four runs of the same configuration: run-to-run spread is decode 5.3-6.0 t/s and wall 275-363 s. A3 missed "touching shifts are short rest, not overlap" (model variance; code reviewed, benign). shift-roster now 4/5 across all runs.

Single-request repair (interval coverage, ~462 prompt tokens, ~220 generated), independently scored after review and hash pinning (1116 checks):

| Arm | Context | Budget | Draft | Decode t/s | Prompt t/s | Slots | Hit % | Score |
|---|---|---|---|---|---|---|---|---|
| B-ram1 | 64K | 1 | DFlash2 | 5.75 | 26.2 | 236 | 15.7 | 1116 |
| B-ram4 | 64K | 4 | DFlash2 | 4.76 | 40.3 | 325 | 18.9 | 1096 |
| B-ram6 | 64K | 6 | DFlash2 | 4.62 | 41.9 | 304 | 19.3 | 1096 |
| C-ctx4k | 4K | 4 | DFlash2 | 5.65 | 41.2 | 454 | 23.1 | 1116 |
| C-ctx16k | 16K | 4 | DFlash2 | 5.81 | 28.5 | 391 | 21.0 | 1116 |
| C-ctx32k | 32K | 4 | DFlash2 | 4.83 | 43.2 | 305 | 17.9 | 1096 |
| D-nodraft | 64K | 4 | off | 4.54 | 41.9 | 680 | 31.3 | 1096 |

The 1096 scores all fail the same edge (empty iterator: `if not intervals` before consuming the input, then `normalized[0]`); they do not track any configuration (sampling variance).

Readings (n = 1 per arm, small effects are within the A-arm spread of about +-6 %):
- Context: 4K/16K gave ~20 % faster decode than 32K/64K for this short request, consistent with more GPU slots and a higher hit rate.
- RAM budget: a larger budget sped up prompt processing (1 GiB 26 t/s vs 40-42 t/s at 4/6 GiB) but showed no decode gain on a 220-token answer. This contradicts the historical 64K agent figures (6 GiB 6.0-6.3, 1 GiB 4.1 t/s) and is not conclusive.
- DFlash2: +5 % decode over no draft here, because the draft model's VRAM halves the expert cache (325 vs 680 slots). Acceptance stays 86-95 %.
- Live session with the new accounting (22:41): auto admission 6 GiB at 16.0 GiB free; predicted peak use 12.0 GiB, measured drop 9.66 GiB (engine peak working set 8.38 = budget 6 + 2.38 non-budget; other processes and cache 1.28). The long (80-min) 1 GiB ticket-quote session earlier dropped 8.97 vs 7.0 predicted, so the 6.0 GiB 64K overhead stays.

Throughput target: the 10 t/s research target was not reached; best observed decode is 5.98 t/s on agent work.

## 4. Remaining bottlenecks
1. SSD-bound decode (hit < 25 %): more GPU expert slots are the main lever, and VRAM is contested by the 64K KV cache, the draft model and other applications.
2. Prefill re-streams experts per long turn; only engine-side changes (layer batching, prompt cache) can address this.
3. RAM lend coverage 0: the host tier is not used for lending; needs engine investigation, not a Hermes-Lab change.
4. Agent wall time is dominated by per-turn overhead (~6 s) and decode, not by Hermes-Lab orchestration.

## 5. Rejected hypotheses and failed experiments
- **kv-grow** (A2/A3): rejected for this configuration. The engine disables it ("one GPU, a profile, the whole K/V in VRAM, every expert in RAM ..."); slots and VRAM were identical to base.
- **Re-admission v1**: a live test showed it would downgrade a freshly admitted, safe 6 GiB session (equivalent RAM omits ~1.4 GiB of shared-GPU backing and cache). Fixed before any production use; the test case is pinned.
- **Matrix run 1** (experiments/resource-matrix-20261205-214953): invalid. The ticket-quote waiter shell was stopped from outside this session at ~21:58, killing the daemon mid self-check; the orphaned engine held memory and the port. Recovered by ownership records (6 terminated, 0 refused). The ticket-quote self-check rerun has no result.
- Requirement self-check (earlier today): 2 runs, 0 real bugs caught, 1 false alarm; now opt-in.

## 6. Risks and rollback
- Re-admission relaunches cost one engine start (~30 s) at a step boundary; bounded by the 600 s minimum age and hysteresis. Rollback: call `session.ensure(..., adapt=False)` in runner.run (one argument).
- Gateway cleanup ends Hermes processes left by the step's own profile only (verified pid + create time + name). Rollback: remove the `else:` block after the poll loop in `hermeslab/hermes.py` `run_agent`.
- Backups: backups/daemon-20261205-pre-engine-meter.py, backups/resource_supervisor-20261205-pre-engine-meter.py, backups/Invoke-StrataThroughput-20261205-pre-engine-meter.py, backups/manifest-20261205-1925.json.

## 7. Recommended production configuration
- Admission: `auto` (64K overhead 6.0 GiB, reserve 3.5 GiB, start gate 12 GiB): unchanged, confirmed by accounting.
- Re-admission at step boundaries: on (as fixed).
- Context: 64K for Hermes agent work (multi-turn prompts grow past 16K). Candidate, not yet adopted: 16K for single-request deterministic repair/ask (decode +20 % in one run); adopt only after repeated matched runs.
- DFlash2: keep (small net gain, high acceptance); revisit if a smaller draft model or more VRAM becomes available.
- kv-grow: off (not applicable).
- Hermes gateway cleanup: on.
- Benchmarks: sequential, through `Run-ResourceMatrix.py`, which now waits for no lease and no engine.

Next evidence to gather: repeated matched arms (n >= 3) for 16K vs 64K repair and 4 vs 6 GiB agent decode; a long-prompt prefill arm; a live multi-step task that exercises an actual re-admission relaunch.
