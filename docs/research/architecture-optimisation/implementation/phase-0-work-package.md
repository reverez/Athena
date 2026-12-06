# Phase 0 work package: lifecycle, recovery and operational reliability

Status: **open**. This is the single list of the remaining lifecycle and recovery issues after PR #1 was merged
(de027b5, 2026-12-06) as an **experimental development baseline**. It replaces the "Next:" clause of the Phase 0 row
in the [roadmap](roadmap.md). Its focus is operational reliability, bounded live validation and practical use. It is
not a new architecture review.

**What the merge does not change:**
- It does not authorise unattended inference.
- It does not establish production readiness.
- It does not promote any experimental configuration: the Qwen3.6-35B-A3B canary and prefill arms, and ADR-025..031,
  which stay Proposed.

Every hardware safeguard stays in force:
- One lease.
- Resource supervisor.
- RAM admission.
- Ownership-checked cleanup.
- No raw storage queries.
- Live runs from the main checkout only.

**Owners:**
- **runtime:** the operational session, which owns `hermeslab/` and the lifecycle scripts (see
  [git workflow](../../../git-workflow.md)).
- **experiments:** owns `scripts/supervised_run.py` and the Qwen3.6 scripts.

Shared-file edits follow the git-workflow rules.

## Items

| ID | Issue | Evidence | Owner | State | Done when |
|---|---|---|---|---|---|
| P0-1 | **Interactive Hermes idle-timeout defect (confirmed; fixed, pending first live interactive use).** Working sessions were stopped as "idle for 20.0 min". | The record is the runtime owner's incident report `reports/incident-20261206-interactive-idle-timeout.md` (main checkout; lands with the runtime owner's next commit). It is not re-specified here. | runtime | Fixed in the main checkout: `hermeslab/activity.py`, `daemon.serve()`, request holds in `session.chat`, an interactive Hermes client with heartbeat and progress probe, `agent --continue`, ADR-036, and `scripts/Test-SessionActivity.py` (37 checks, in selftest). A live check passed; the interactive TUI itself has not been driven live. | First attended live interactive Hermes session: it keeps working past the idle limit without being stopped, and still stops once idle. Receipt recorded. |
| P0-2 | **Daemon lease release is not proven.** `hermeslab/daemon.py` calls `lease.release(me)` after `engine.stop()` without checking the result. If stop raises, the lease is left behind and goes stale once the daemon exits. If an engine or port survives, the lease is released anyway. | Code on main (de027b5), `daemon.py` `finally` block. | runtime | Implemented offline, PR pending (issue #5): `daemon.shutdown()` reuses the contract from `supervised_run.py`; the barrier is written before receipt/telemetry work; a failed receipt write also fails closed; `scripts/Test-DaemonCleanup.py` (28 checks). Not run against a real engine (P0-8). | The daemon uses the same contract as the experiment scripts: `stop_and_verify_engine`, `cleanup_verdict`, `settle_lease` (moved into `hermeslab/` if the owner prefers). Offline test: a stop exception, a surviving process or a busy port writes the recovery barrier and keeps the lease. |
| P0-3 | **Other launchers.** `scripts/Invoke-StrataThroughput.py` releases the lease unconditionally. `Eval-SelfCheck.py` and the benchmark harness must be checked against the same contract. | Code on main | runtime | Open | Every script that launches an engine either uses the shared contract or has an equivalent tested path (the Phase 0 exit gate). |
| P0-4 | **Barrier visibility.** `hermeslab status` and the session preflight do not show `state/recovery-required.json`. Sessions are still refused, through `RecoveryRequired` from `lease.acquire()`, but the message is indirect. | PR #1 limitation | runtime | Implemented offline, PR pending (issue #7): `hermeslab/recovery.py`; `status` shows reason, run, writers and recorded owners and says not ready; `start` refuses first with explicit steps; clear needs the inspection token and proof (no recorded owner, engine, live lease holder or session process; port free); `scripts/Test-RecoveryVisibility.py`. Not run live. | `status` shows the barrier with its reason and run. `start` says "recovery required" and names `scripts/Clear-InferenceRecovery.py`. |
| P0-5 | **Barrier write failure.** If the barrier itself cannot be written, the run keeps the lease, warns and exits 3, but that lease goes stale once the process exits. | PR #1 limitation | experiments | Open | A second, independent fail-closed record (for example under the run's receipt directory, checked by `recovery_required()`), or a documented decision that the residual risk is accepted. |
| P0-6 | **Hermes gateway leftovers in the benchmark harness.** Every Hermes one-shot leaves a detached `hermes_cli gateway run --idle-exit` (~320 MiB) for up to 600 s. `hermeslab/hermes.py` now cleans these up; `Test-HermesMultiFileTask.py` deliberately does not (matrix comparability). | Journal, orchestration finding E | runtime | Open (decision needed) | Either clean them up in the harness and mark older arms as not comparable on RAM, or account for the leftover in admission overhead. |
| P0-7 | **Receipt directory collisions.** Experiment receipt directories are stamped per second, so two runs in the same second fail `mkdir`. | Found by the PR #1 end-to-end tests | experiments | Implemented, in review (issue #9, branch `fix/experiment-receipt-ids`): `supervised_run.new_run_dir()` creates each receipt directory with an exclusive mkdir and a `-2`, `-3`… suffix on collision; a directory that cannot be created is a refusal (exit 2) before the lease is taken. Offline tests R6 in `Test-SupervisedRun.py`. | A unique suffix, or a refusal with exit 2 instead of an uncaught error (which now exits 3). |
| P0-8 | **Bounded live validation of the safety layer.** None of the PR #1 paths (verified cleanup, `settle_lease`, barrier, process-owning workers) has run against a real engine. | PR #1 limitation | experiments | Open; needs the owner's go-ahead per run | One attended, bounded canary from the main checkout: `Invoke-Qwen36Canary.py --skip-hermes`, under the lease and supervisor, with no other engine or lease live. The receipt must show `engine_cleanup.ok`, `cleanup_ok: true`, the lease released and no barrier. No fault injection on the live host. |
| P0-9 | **Practical use after P0-1.** Measure what an interactive session costs and delivers once the idle fix lands. | Follows P0-1 | runtime | Open | One attended interactive Hermes session on a real task with the session receipt (duration, busy share, stop reason) recorded; used to set the idle default. |

**Order:**
1. P0-1, P0-2 and P0-4 first: runtime-owned, offline.
2. Then P0-3, P0-5 and P0-7.
3. P0-8 and the P0-1 live check run after that, one at a time, attended.
4. Verify P0-6 by comparing the process and RAM evidence from an attended run with the versioned harness.

## Offline launcher and ownership follow-up

The [runtime coordination issue](https://github.com/reverez/Athena/issues/29) tracks the review
and integration queue. The [machine-wide lease](../../../runtime-interfaces.md#inference-lease)
retains authority across worktrees and failed recovery writes. The recovery command revalidates
the operator's inspected record before clearing it.

[Issue #6](https://github.com/reverez/Athena/issues/6) covers Strata, InferSSD, the control suite,
the resource matrix, routed programs and the Hermes benchmark harnesses. The launchers verify
cleanup and write a receipt before releasing ownership. The matrix stops after an abort,
cancellation or unproven settlement. The contained Hermes harness uses a new receipt version.
Legacy raw diagnostic launchers refuse and point to supported supervised commands. Portable
coverage is recorded in the PR. Physical validation remains part of the attended exit gate.

## Exit gate (unchanged from the roadmap, with the live items added)

- `scripts/Test-SupervisedRun.py` and the full portable suite pass.
- Every engine-launching script uses the shared contract or an equivalent tested path.
- P0-1 and P0-8 have passed their bounded live checks, with receipts.

No Phase 2+ live run starts on a script that does not meet the gate. Experimental configurations are promoted only
after their own live validation.
