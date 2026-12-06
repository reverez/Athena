# Hermes-Lab user guide (v0.1, supervised autonomous release)

Everything runs locally on this laptop: native Windows inference, loopback only, no cloud fallback.
One entry point does everything. From the Hermes-Lab folder:

    .\hermeslab.ps1 <command>        (PowerShell)
    hermeslab <command>              (cmd.exe, via hermeslab.cmd)

## First steps
| Goal | Command |
|---|---|
| Check readiness (models, runtimes, RAM admission, GPU, disk, session, lease, tasks) | `.\hermeslab.ps1 status` |
| Start the primary model (Qwen Flash-Next, 64K, RAM budget chosen automatically) | `.\hermeslab.ps1 start` |
| Start the fast specialist instead (Gemma E4B) | `.\hermeslab.ps1 start --model gemma` |
| Ask one question | `.\hermeslab.ps1 ask "..."` |
| Chat (multi-turn, `/reset`, `/exit`) | `.\hermeslab.ps1 chat` |
| Use Hermes's own interactive agent on the local model | `.\hermeslab.ps1 agent --workspace C:\path\to\scratch` |
| Resume the last Hermes conversation | `.\hermeslab.ps1 agent --continue` |
| Stop the model and every engine process it owns | `.\hermeslab.ps1 stop` |
| Offline regression tests (no inference) | `.\hermeslab.ps1 selftest` |

A session is reused by every command until you stop it, it is idle for 20 minutes (`--idle-minutes`; work in progress, an open Hermes that is working, and requests in flight all count as activity) or it
reaches its maximum lifetime (4 h, `--max-hours`). Only one model is loaded at a time; a task that needs
the other model switches automatically (stop, then start: ~15–35 s).

## Autonomous tasks
    .\hermeslab.ps1 task submit --workflow <name> --objective "<what you want>" [--source <folder>]
                                 [--accept "<command that must pass>"] [--criterion "<words>"]
                                 [--mode plan|supervised|autonomous] [--run] [--detach]

`.\hermeslab.ps1 workflows` lists the workflows:

| Workflow | What it does | Needs |
|---|---|---|
| repo-analysis | structure, components, tests, risks, recommendations | `--source` |
| bug-investigation | reproduce and locate the root cause; findings report | `--source`, optional `--accept` reproduction command |
| feature | implement, verify, patch | `--source`, `--accept` recommended |
| multi-file | coordinated change across files, verify, patch | `--source`, `--accept` recommended |
| tdd-fix | make failing tests pass without touching tests | `--source`, `--accept` (the tests) |
| doc | technical document from the source | `--source` |
| research | answer from local files only, cited by path | `--source` (the documents) |
| plan | dependency-ordered plan, no execution | optional `--source` |
| project | decompose into stages, execute each with the agent, verify, patch | `--source` |

Modes:
- **plan** pauses before any step that changes the workspace and after decomposition. Review
  `deliverables`, then `task approve <id>`.
- **supervised** (default) runs fixed workflows straight through, but pauses after a model-generated
  decomposition (`project`) for approval.
- **autonomous** runs to the end, including bounded correction and escalation.

Follow and control tasks:

| Goal | Command |
|---|---|
| List | `task list` |
| Progress, steps, models used and why, verification, recent events | `task show <id>` |
| Run or resume (also after a crash) | `task run <id>` (`--detach` for background) |
| Approve a pause | `task approve <id>` |
| Cancel (stops the current step's processes) | `task cancel <id>` |
| After a crash or reboot: mark interrupted tasks resumable, clean up a lost session | `task recover` |
| Re-run failed steps | `task run <id> --retry-failed` |
| Apply a finished task's changes to your folder | `task apply <id>` (shows the list), then `task apply <id> --yes` |

## What happens to your files
- `--source` is **copied** into `state/tasks/<id>/workspace` (skipping `.git`, dependency folders and
  files over 5 MiB; 200 MiB limit). Your folder is never modified by a task.
- Results go to `state/tasks/<id>/deliverables`: `summary.md`, `changes.patch`, `changed-files.json`, and
  reports or plans.
- `task apply --yes` is the only command that writes into your folder, and it refuses if your folder
  changed since the task copied it.

## How work is routed and checked
- Mechanical steps (context collection, retrieval, verification, packaging) are deterministic code.
- Agent steps (tool use in the workspace) run the native Hermes agent on Qwen with Hermes's own approval
  rules; tool calling is verified only on Qwen.
- Bounded writing goes to Gemma when it is loaded or Qwen cannot start; otherwise to Qwen. Every step
  records the model and the reason (`task show`).
- Acceptance commands run in the workspace with a memory cap, a process cap, a timeout, no credentials
  and no network proxy. This bounds resources; it is not a security sandbox, which is why work happens on a
  copy and you review the patch.
- Requirement self-check (experimental, opt-in with `--self-check`; feature, multi-file, tdd-fix): after
  the acceptance commands pass, one agent step lists every written requirement (`requirements.md`,
  quoting the spec), writes one executable check per requirement (`spec_check.py`) and fixes failures; then
  the acceptance commands and those checks are re-run deterministically. Its changes are kept only if all of
  them pass; otherwise the verified code from before the self-check is delivered and the unresolved checks are
  listed as warnings in `summary.md` and `task show` (they may be wrong checks or real gaps). It adds a long
  agent step (20-70 min on Qwen so far) and has not yet shown a benefit, hence opt-in.
- For a reviewed verifier, submit a code-changing task with `--verification-script <reviewed.py>`
  outside the source folder (not together with `--self-check`). A failed reviewed check stops for
  operator review; its detailed output stays in the step log. Candidate or verifier drift blocks delivery
  and apply. Submit a new task to verify changed code. See [Software Factory](software-factory/README.md)
  for supervised Spec Kit draft submission. These features are offline-tested; not a security boundary.
- A failing ordinary acceptance verification re-runs the agent with the failure output (bounded attempts). A failed specialist
  step escalates to Qwen. If it still fails the task stops in `needs-review` with the evidence. It never
  silently claims success.

## Hardware protection (always on)
Every session runs under the resource supervisor ([safety policy](safety-policy.md)): RAM admission before
launch, memory, commit, write, paging, GPU temperature and free-disk limits every ~2 s, exclusive inference
lease (sessions and benchmarks never overlap), ownership-checked process cleanup, idle and lifetime limits.
Session receipts are in `state/sessions/`. SSD and CPU temperature are not readable without admin/raw
queries and are reported as unavailable.

## Limits of this release
- Decode is 4–7 tokens/s on Qwen (SSD-bound); an agent coding task takes about 4–6 minutes.
- Measured on four held-out multi-file runs: 3 passed hidden checks, 1 missed two spec rules. Verify
  results; do not treat them as frontier-level.
- Only verified models run. LFM3-1.7B and Qwen3.6-35B-A3B are research candidates; downloading them needs
  your authorisation.
