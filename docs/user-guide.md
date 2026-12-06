# Hermes-Lab user guide (v0.1, supervised research prototype)

Athena is configured for native Windows local inference, using loopback endpoints with no configured cloud fallback. This is a routing policy, not an enforced network or filesystem security boundary. Release A is intended only for attended, supervised work with trusted inputs, trusted code and disposable workspaces; the owner must approve its release scope. Keep approval prompts enabled, do not expose secrets or sensitive files, and do not allow agents to write into real projects.
Use Athena's managed entry point rather than launching Hermes directly. From the Hermes-Lab folder:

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
| Resume the last Hermes conversation in the original disposable workspace | `.\hermeslab.ps1 agent --continue --workspace "C:\path\to\scratch"` |
| Stop the model and every engine process it owns | `.\hermeslab.ps1 stop` |
| Offline regression tests (no inference) | `.\hermeslab.ps1 selftest` |

A session can be reused until you stop it, the idle timeout expires (20 minutes by default, `--idle-minutes`), or it reaches its maximum lifetime (4 h, `--max-hours`). In-flight inference and recognized activity can keep the session active; simply having Hermes open does not. **A tool command running without inference may not reset the idle clock.** The current wrapper probes visible non-Hermes descendant processes and changes to the Hermes session database while its session registration is valid. This is a sampled activity signal, not a guaranteed tool-turn hold. Before PR #103, a replaced session left the old wrapper unregistered. The merged #103 now attempts to re-register an open wrapper when endpoint, model and context match. That behavior is offline-tested, not a new attended lifecycle result; the review identified outstanding race and configuration-validation gaps. A same-port connection or reattachment message alone does not establish safe recovery. The wrapper may print that nothing was sent elsewhere or that the next message will use the replacement session; neither message independently verifies effective routing or network egress. Follow the manual restart procedure below even when these assurances appear. The attended lifecycle test on 6 December 2026 passed at a deliberately short three-minute timeout, but one tool command lasted about 181 seconds and narrowly avoided an idle unload. Use the default 20-minute timeout for ordinary attended work; do not rely on a reduced timeout to preserve an active tool turn, or extend the lifetime or disable protection as a workaround. Only one model is loaded at a time; a task that needs the other model switches automatically.

### If interactive Hermes loses its model

1. Stop issuing new work; inspect `hermeslab.ps1 status`. If cleanup, lease state or recovery protection is uncertain, follow the recovery instructions in the status output; do not clear a barrier or launch a second engine.
2. For supervised use, exit the old interactive Hermes wrapper even if automatic reattachment reports success; this is conservative operator guidance until the outstanding #103 review findings and attended reattachment validation are resolved. If the previous session is confirmed clean and admission allows it, follow the managed start/resume procedure, using a newly launched `hermeslab.ps1 agent --continue --workspace "C:\path\to\scratch"` wrapper, substituting the exact original disposable workspace. Without `--workspace`, the wrapper defaults to `state/agent-workspace`; `--continue` resumes the most recent conversation in the shared managed profile, not necessarily the intended conversation. Inspect the original workspace, confirm the resumed conversation and the displayed working directory, and verify replacement-session readiness and new client registration before issuing work. If any of these cannot be verified, stop and seek operator review rather than continuing.
3. Ignore upstream suggestions to add a fallback provider (`hermes fallback add`) or use a direct `hermes --resume` command. Neither is an approved Athena recovery path. Never configure a cloud fallback; use only the managed local profile. The merged wrapper attempts to pre-seed shared metrics off; choose no-sharing if an optional telemetry prompt nevertheless appears. Provider/fallback drift warnings are periodic and incomplete (e.g. an altered base URL or missing auxiliary route may evade them); no absence-of-warning or network enforcement guarantee is made.

## Supervised tasks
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
- **autonomous** is an implementation mode that can run through bounded correction and escalation without the ordinary plan pause. It is **not approved for Release A use**; use the supervised mode with attended approvals instead.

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
- For task-runner workflows, `--source` is **copied** into `state/tasks/<id>/workspace` (skipping `.git`, dependency folders and files over 5 MiB; 200 MiB limit). This is a workflow convention, not an enforced restriction on a same-user process. Use a trusted disposable source copy for the supervised alpha.
- The interactive `agent --workspace` command operates directly in the supplied workspace. Give it only a disposable directory, never a real project. Review and manually promote intended changes after the session.
- Results go to `state/tasks/<id>/deliverables`: `summary.md`, `changes.patch`, `changed-files.json`, and
  reports or plans.
- The task-runner delivery path requires explicit `task apply --yes` and refuses if its source changed since copying. For Release A, apply only to a disposable source copy; manually review and promote intended changes to a real project. Interactive editing does not use this delivery gate.

## How work is routed and checked
- Mechanical steps (context collection, retrieval, verification, packaging) are deterministic code.
- Agent steps (tool use in the workspace) run the native Hermes agent on Qwen with Hermes's own approval
  rules; tool calling is verified only on Qwen.
- Bounded writing goes to Gemma when it is loaded or Qwen cannot start; otherwise to Qwen. Every step
  records the model and the reason (`task show`).
- Acceptance commands use bounded execution (memory/process caps and timeout) with pattern-based environment scrubbing and advisory proxy settings. These controls do not guarantee credential exclusion, network denial or filesystem isolation; same-user file access remains possible. Interactive Hermes does not have the same job-object caps. Use trusted code and disposable workspaces, and review the patch.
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
- Only verified models run. LFM3-1.7B and Qwen3.6-35B-A3B are research candidates; downloading them needs your authorisation. The attended Qwen3.6 safety canary passed operationally but did not emit the required tool call; this is not model promotion.
- See [the P0-1 attended evidence and findings](https://github.com/reverez/Athena/issues/4), [execution boundary](execution-boundary.md), and [Release A acceptance tracker](https://github.com/reverez/Athena/issues/12). No unrestricted or unattended autonomy is established.
