# Release A: canonical integration, rollback and attended live validation

Use [the focused attached-idle follow-up](#current-release-a-gate-attached-idle) for the outstanding Release A
operational check. Sections 1–5 record the original [PR #58](https://github.com/reverez/Athena/pull/58) integration
and initial validation procedure for the canonical checkout (`C:\Users\arnav\Documents\dev\Projects\Hermes-Lab`).

Offline tests and CI are not live validation. Every live step below needs the owner's explicit authorization at the time it runs.

## Current Release A gate: attached idle

Release A remains on hold. Preserve the [two-session evidence at `1a4dca0`](https://github.com/reverez/Athena/issues/4#issuecomment-7460693860)
for explicit stop, compatible reattachment, the tool run past the idle limit, and verified cleanup. The separate
[attached-idle attempt](https://github.com/reverez/Athena/issues/4#issuecomment-7460866801) ended at the authorized
cutoff with a managed stop. The remaining check is automatic shutdown while Hermes is still attached.

[PR #117](https://github.com/reverez/Athena/pull/117) replaced file timestamp activity with bounded semantic
activity detection and merged as `e70152157abf225baf9246eb4295b62197ebaff5` after
[independent review](https://github.com/reverez/Athena/pull/117#pullrequestreview-6212012233).
The canonical validation pin is `1a4dca05b47987392edee46f9e681c8d8bf1490e`. Before any launch, separately
authorize synchronization to a named, reconciled commit that contains #117. Verify its ancestry, exact-head CI
and intervening changes. At a quiet point, record the current pin and preserve the disposable workspace, local
receipts and state with verified copies. After the authorized synchronization, confirm the exact clean canonical
SHA and run the offline selftest there. Keep historical evidence tied to its original SHA.

### One owner-authorized attended slot

1. Record the authorized SHA, operator and cutoff. Use a single session with the owner present and a six-minute
   maximum measured from the guarded slot start, including startup and attachment. Recheck a free lease, clear
   recovery state, no engine or listener, sufficient RAM and all admission conditions. Keep the existing admission,
   resource and thermal limits. Confirm that the operator can continuously observe supervisor telemetry and stop
   the owned session before launching.
2. Start the managed Qwen session from the canonical checkout with the two-minute idle timeout. Attach Hermes
   through `hermeslab agent --continue` in the original disposable workspace. Record ready and attachment times,
   the matching daemon and receipt identity, and a fresh interactive registration. At the prompt, leave Hermes
   attached and idle without submitting any prompt, tool or other workload.
3. Watch the fresh receipt's telemetry from its first sample and observe daemon activity, registration and request
   holds through automatic shutdown. A missing stream or a gap reaching 15 seconds is loss of observation.
   Record the last meaningful activity, idle duration, shutdown reason and timestamps, sample coverage and
   resource peaks or minima. Judge the observed timing against the 120-second idle limit and the daemon's bounded
   quiet confirmation. An explicit stop, lifetime expiry or incomplete observation leaves this check open.
4. Stop the owned session immediately on the first supervisor warning, failed precondition, loss of telemetry or
   observation, unverified cleanup, unexpected writes outside the workspace, approval bypass, or cutoff.
   If it is still running, use the managed stop against the verified session identity
   from the [existing #4 protocol](https://github.com/reverez/Athena/issues/4#issuecomment-7460236319).
   Record the reason, preserve any recovery barrier and end the slot. A retry needs separate authorization.
5. For a pass, the receipt must identify an idle shutdown while the observed Hermes client was attached, confirm
   cleanup and lease release, and agree with the process and listener checks. Record that owned engine processes
   are gone, the session port is free and no barrier remains. Exit the Hermes wrapper normally and verify client
   cleanup and workspace preservation. Preserve the original receipt, telemetry, timeline and cleanup evidence
   locally. Post a sanitized, exact-SHA summary on [#4](https://github.com/reverez/Athena/issues/4) and
   [#12](https://github.com/reverez/Athena/issues/12) for independent operational assessment.

Keep #4 and #12 open pending independent operational acceptance and the owner’s release decision.

## 1. Preconditions (all required)

| Check | How |
|---|---|
| Exact-head CI is green | `gh pr checks 58` on the head SHA that will be merged |
| Independent QA verdict on that same SHA | the QA review on #58 names the head SHA and has no open blocking findings |
| Owner authorizes the merge | a recorded DECISION on [#29](https://github.com/reverez/Athena/issues/29); no self-merge |
| No inference is running | `.\hermeslab.ps1 status`: no session, lease free, no recovery barrier |
| No recovery barrier anywhere | `python scripts\Clear-InferenceRecovery.py` prints `no recovery barrier or stale lease` (exit 0). Inspect only; never `--clear` without review |
| Canonical checkout is clean | `git status --short` is empty on `main` |

## 2. Integration

1. Record the rollback point, the current canonical SHA. On 2026-12-06 this was `3419def`.

       git -C C:\Users\arnav\Documents\dev\Projects\Hermes-Lab rev-parse HEAD

2. Back up the local-only state by copying it, never moving it: `state\` (about 60 MB) and
   `%LOCALAPPDATA%\Athena\held-out\` if it exists. Copy both to a dated folder outside the repository.
3. The owner merges #58 on GitHub.
4. Fast-forward the canonical checkout. If `--ff-only` fails, stop: the checkout has diverged and needs review.

       git fetch origin
       git merge --ff-only origin/main

5. Run the offline checks from the canonical checkout. They prove nothing about live behaviour.

       .\hermeslab.ps1 selftest
       .\hermeslab.ps1 status

6. Post a CHECKPOINT on #29 with the old SHA, the new SHA and the selftest summary.

### What changes for existing state

- **Reviewed verifiers.** New tasks keep them outside the task tree, in `%LOCALAPPDATA%\Athena\held-out\<id>\checks.py`
  (a `-held-out` sibling of `HERMESLAB_STATE` when that is set). Older tasks keep working through the legacy
  `state\tasks\<id>\verifier\checks.py` fallback.
- **Machine lease and recovery barrier.** They stay in `C:\ProgramData\Athena\inference\`, with the same format.
  The integration does not touch them.

## 3. Rollback

Roll back if the offline checks fail after integration, or if a live step below finds a lifecycle defect.
Do not roll back while a session is running: stop it first (`.\hermeslab.ps1 stop`) and confirm that `status` shows
the lease free and no barrier. Leave any barrier in place for review.

1. **Local, immediate, non-destructive.** Check out the rollback point detached. No commits or worktrees are removed.

       git switch --detach <rollback SHA>

2. **Repository.** Open a PR that reverts the merge with `git revert -m 1 <merge SHA>`. It needs the normal review and
   exact-head CI. Never force-push or reset `main`.
3. **State.** Leave the state in place. Restore the backup from step 2.2 only if a run corrupted state. The rollback
   point does not read `%LOCALAPPDATA%\Athena\held-out\`, so tasks created after integration cannot be independently
   verified there. Finish or cancel them before rolling back.
4. Record the rollback, the reason and the evidence on #29 and in the journal.

## 4. Minimum attended live sequence

This needs one attended slot with the owner present and Qwen admission (at least 12 GiB free RAM, shown by `status`).
Close other applications first. If `status` refuses admission, stop and record a BLOCKER. Do not lower the
admission thresholds.

The P0-8 supervised Qwen safety canary ([#10](https://github.com/reverez/Athena/issues/10)) passed on 2026-12-06 on `main`
`3419def`: cleanup verified, lease released, no barrier. That is evidence for `3419def` only. It did not exercise the
code integrated by #58, such as the inference broker or the Software Factory. The steps below are the first live
checks of the integrated code.

Preparation: copy the test workspace `C:\Users\arnav\Documents\Athena-Workspace` to a dated backup.

| Step | Command | Pass condition |
|---|---|---|
| L1 start | `.\hermeslab.ps1 start --idle-minutes 3` | ready; `status` shows our session holding the lease |
| L2 active beyond idle | `.\hermeslab.ps1 agent --workspace C:\Users\arnav\Documents\Athena-Workspace`, then give the agent a cpu_scheduler task that runs longer than 3 min | the session stays up while Hermes works; no idle unload mid-task |
| L3a attached but idle | leave the agent open at its prompt with no request in flight; wait more than 3 min | record the behaviour: whether an open idle agent keeps the session alive or the session unloads, and in that case the agent reports the lost model clearly on its next request; no leaked processes either way |
| L3b genuine idle | exit the agent and wait more than 3 min | the session unloads by itself; `status` shows no session, lease free, no barrier; no engine process; port free |
| L4 work retained | inspect the workspace | the agent's cpu_scheduler changes are present after the unload |
| L5 explicit stop with a client attached | start again, open `agent`, then from a second terminal `.\hermeslab.ps1 stop` | stop completes with cleanup verified; the agent reports the lost model clearly; lease free, no barrier |

Record the session receipts, the `status` output after each step and any warnings on
[#4](https://github.com/reverez/Athena/issues/4) and #29.

### Abort rules

- **A recovery barrier appears, or cleanup is not proven.** Stop. Run `Clear-InferenceRecovery.py` without `--clear`,
  record the output, and do not start another engine.
- **The supervisor warns about RAM, temperature or writes.** Stop the session and record the warning.
- **The agent edits outside the workspace, or an approval is bypassed.** Stop and treat it as a release blocker.

These steps are functional evidence only. Same-user tools can read the held-out verifiers and the
checker sources, so the steps make no claim of confidentiality, security isolation or blind evaluation. That
remains open in #11.

## 5. After the gates pass

Release A also needs the [#11](https://github.com/reverez/Athena/issues/11) execution-boundary write-up and the
[#12](https://github.com/reverez/Athena/issues/12) release records. Practical use resumes only after the owner approves the alpha.
