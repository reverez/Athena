# Lead checkpoint 2026-12-07 (autonomous Lead directive)

A resumable handoff for any Claude, Codex or Athena instance. Everything below is offline work. Nothing ran
live: no inference, no runtime promotion, and no stable-main merge. Review was done by separate
fresh-context Claude agents and by mutation testing. That is self-review, not external review.

## Candidate integration branch

The branch is `integration/selfdev-candidate`, tracked as draft PR #128. It must not merge without owner
approval. It holds `--no-ff` merges onto `main` 9a3f14d, in this order:

| Merge | PR | Head merged | What |
|---|---|---|---|
| addd6d2 | #110 | test/selfdev-combined-integration | self-development foundations (task pack, Git capture, staging, receipt, settlement) |
| 2c76324 | #126 | 8ebd8df | Lead pipeline: one custody record from capture to settlement |
| 2f1b013 | #127 | 78d8056 | #97 scope history (#97 exact head 49932aa in ancestry), frozen plan, receipt-bound history, native task-root anchor |
| 7501e12 | #129 | dc6523c | `pilot.py`: attended-pilot wiring to the native task store, bounded capture, write-once custody |
| 540c621 | #134 | 437e703 | fixes from fresh-context reviews of #97/#110/#126/#127 |
| e4fa082 | #130 | feat/exp12-t0-observation | EXP-12 T0 observation harness with controls (#11) |

Combined-tree CI on e4fa082 passes all six jobs:
- portable: the full runtime suite, including factory 135;
- the self-development suites: taskpack 44, settlement 10, git_export 26, pipeline 57;
- the EXP-12 `observe` job.

Stack for review and merge, in order:
- #110 → #126 → #127 → #129 → #134;
- #130 is independent, based on main;
- after #127 lands, close #97 as superseded by its exact ancestry.

## What works (offline, synthetic or native-store tests)

- **Attended self-development chain.** It runs through the `pilot.py` CLI:
  - `start`: pinned pack, Git capture at the pack's commit, then staging;
  - `create`: the Lead creates the task with native `tasks.create` and freezes it at once (exact
    workspace and source strings, copy review, pristine plan);
  - `gate`: the bounded workspace capture, the exact inspect transition, and the one-attempt receipt;
  - `review`: #97 history over the pinned final task bytes;
  - `settle`: the same receipt bytes, the native deliverables, two captures, projection and settlement.
- **Capture** refuses links, junctions, hard links, case aliases and alternate data streams.
- **Custody** is write-once and must be disjoint from the task store, repository and staging parent.
- **EXP-12 at T0** (`sandbox.run`):
  - escaped: file write outside the workspace, profile secret, unmatched environment variable,
    held-out verifier, lease file, loopback socket;
  - contained: per-process memory, process count, descendants.
  - This matches docs/execution-boundary.md, on this machine and on hosted Windows CI.

## Known limits (not done)

- **Never run live.** The first attended pilot needs owner authorization and a live slot (Release A/T0
  scope).
- **Custody directory and held-out verifier** are plain same-user files. Protecting them needs an
  enforcing tier (#11 T2/T3).
- **History** is a postcondition check after the task finishes, not prevention. Only one agent attempt is
  supported.
- **Hermes agent path** has no job object and no isolation. EXP-12 does not probe it.
- **Plain `settle` and standalone `review_completed_slot`** do not compare `source`/`workspace` with the
  record; only the history path does.
- **Not started from the directive:** campaign orchestration (#116), the watchdog, M1 acceptance
  evidence, and M2–M6.

## Owner decisions pending

1. Authorize promotion of the stack to stable `main` (#110 → #126 → #127 → #129 → #134, then #130).
2. Accept or amend the T0 scope in docs/execution-boundary.md §3, then authorize the first attended
   self-development pilot. It would use `pilot.py`, one task pack, one attempt, and a live Qwen slot.
3. Choose the enforcing tier for #11:
   - T2: MXC, which needs a download and a telemetry decision;
   - T3: a dedicated low-privilege user, which is a one-time security change.
   EXP-12 is the acceptance test for either.
4. Release A is on HOLD pending the #117 correction and an authorized attended lifecycle check (docs/status.md).

## Next actions (offline, in order)

1. Prepare the first attended pilot task pack: a small, real, reviewable Athena change, with its
   verifier and runbook. Ready it for an owner go.
2. Probe the agent path under EXP-12, using a scripted command through `hermes.run_agent`'s environment
   (no model), to record its gaps.
3. Durable campaign coordinator from #116 (P3): task graph, persistent state, reservations, checkpoints,
   recovery, budgets. Reuse the runner, supervisor and broker; do not add a second scheduler.
