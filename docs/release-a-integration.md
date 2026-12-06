# Release A: canonical integration, rollback and attended live validation

This procedure takes the reviewed combined preview ([PR #58](https://github.com/reverez/Athena/pull/58)) into the
canonical live checkout (`C:\Users\arnav\Documents\dev\Projects\Hermes-Lab`). It then runs the smallest attended
live sequence that closes the remaining Release A gates in [release readiness](release-readiness.md).

Offline tests and CI are not live validation. Every live step below needs the owner's explicit authorization at the time it runs.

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
