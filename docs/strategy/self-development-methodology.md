# Athena developing Athena: supervised bootstrapping and quota continuity

**Status:** proposed operating methodology, 2026-12-06. Not authorization to run inference, change the live installation, merge, or operate unattended. Start only after Release A is formally accepted by the owner. The [master tracker #29](https://github.com/reverez/Athena/issues/29) and [Release A gate #12](https://github.com/reverez/Athena/issues/12) govern acceptance. This protocol is an early supervised dogfooding workflow, not implementation or acceptance of [M6/#28](https://github.com/reverez/Athena/issues/28).

## 1. Objective

Keep useful engineering progress possible when Claude Code and Codex exhaust usage allowances, while retaining the project’s independent review and evidence standards. Athena is a **candidate producer**, not the authority that approves or installs its own changes. A stable, owner-approved Athena build helps develop the next build. Its local inference is not subject to frontier-provider quotas, but is constrained by hardware, operator availability, thermal/resource policy and model quality.

Optimize verified useful work per total elapsed hour, including failed tasks, supervision, switching, review and integration. Do not optimize commit count, generated lines or apparent autonomous activity. No claim of frontier parity or recursive model-weight improvement.

## 2. Continuity model

| Available resources | Dispatch rule |
|---|---|
| Claude and Codex available | Lead assigns hard architecture/integration to frontier implementers; Athena handles small independently checkable tasks where measured benefit exists. |
| One frontier implementer limited | Preserve its handoff, continue nonoverlapping work with the other; Athena takes a preapproved bounded task if the machine is available. |
| Both limited | Owner selects tasks from the prepared queue. Athena produces candidate patches in attended sessions; deterministic tools verify trusted checks; ChatGPT or a human independently reviews when available. |
| No independent reviewer available | Accumulate a small bounded review queue only. Do not promote, merge, expand permissions or claim acceptance. Prefer read-only analysis and deterministic validation. Stop when queue/budget is exhausted. |
| Local inference unavailable | No fallback to cloud from Athena, no alternate engine launch; record blocker, preserve state, use offline deterministic work or wait for owner-directed recovery. |

Cloud agents used separately by the owner for development are not inference fallbacks inside Athena. Do not circumvent provider quotas or reconfigure Hermes fallback providers. Do not follow upstream Hermes error suggestions to add fallback or use unmanaged resume; use the managed entry point.

GitHub is the coordination record, not an automatic task dispatcher. An external human or authorized connector operator transfers the sanitized task pack and returns evidence; Athena does not need GitHub credentials or network access. No automatic issue closure, push or merge.

## 3. Roles and separation of duties

- **Owner:** chooses tasks, authorizes each live slot, accepts risk, approves promotion/release.
- **Lead Engineer:** owns integration, canonical checkout, dependency graph, exact-head review coordination and rollback. If the frontier lead is unavailable, a human can assume this role explicitly or leave candidates queued.
- **Athena (stable build):** plans and implements within the assigned disposable workspace, runs allowed public checks, returns patches and limitations. Never owns its acceptance evaluator or integration decision.
- **Independent reviewer/verifier:** freezes requirements and checks before generation, reviews candidate bytes, controls hidden tests and evidence, verifies full regression/CI against the exact proposed revision. An independent model review supplements deterministic and human judgment; it is not by itself proof of correctness.
- **Deterministic worker:** collects trusted context, runs offline tests/checks and packages artifacts without inference whenever possible.

Shared GitHub identity does not constitute independent review. Record role, exact SHA and verdict; do not have an agent approve its own work. Claims follow [AGENTS.md](../../AGENTS.md) and [Git workflow](../git-workflow.md). One active owner per overlapping file set.

## 4. Task admission and initial backlog

Use one bounded issue/subtask, one baseline, one authorized candidate workspace and one acceptance contract. Prioritize work with low privilege, short context, clear interfaces, no dependencies to install, strong existing tests and low review cost. Do not duplicate claimed work or reopen already-merged scaffolds.

| Lane | Early tasks | Gate |
|---|---|---|
| D0 — deterministic | Doc-link checks, schema/fixture validation, offline regression on trusted sources, digest and report generation | Prefer no LLM. |
| D1 — low risk | Documentation correction with source references; pure utility functions; public test fixtures clearly separated from acceptance | First M1 pilot; reviewed patch only. |
| D2 — bounded engineering | Single-module bug fix, small feature with fixed interface, independently scored code change | Promote task class only after D1 evidence. |
| D3 — multi-file integration | Fill a specific reviewed scaffold, implement an adapter in a limited file set | M2 acceptance plus independent integration and held-out evaluation. |
| D4 — performance/research | Propose experiment candidates, run fixed deterministic searches, analyze evidence | M3/M4 gates and explicit experiment slot. |
| D5 — sensitive system changes | Runtime/lease/supervisor, verifier, broker, permissions, model registry, security and release changes | Not M1 self-development tasks. Requires specialist ownership and separate review; later M6 controls. |

Initial limits (proposed, adjustable only by owner from evidence): one attended task at a time, at most two implementation attempts, 30-minute task target with 45-minute hard operator stop budget (not an assumed CLI flag), one or two writable source files for code tasks, no external dependencies, review queue cap three candidate packets. Respect stricter existing runtime, resource and lifetime limits. Long-running tools must not outlast the approved idle safety margin; until the lifecycle finding is resolved, keep individual commands short and monitor activity. An operator must be present to enforce stop/time budgets not covered by runtime. Do not change supervisor thresholds to meet the target.

Never dispatch a task to build or mutate the currently executing Athena instance. No model downloads, changes to system settings, credential access, external deployments, raw storage diagnostics, direct writes to main, evaluator edits, hidden test discovery, changes to approvals or permission escalation.

## 5. Task pack and handoff contract

The Lead/owner creates a small human-readable task pack before any quota failure; transfer only necessary trusted source bytes and public checks. The full-repo initial import includes local-only artifacts; do not point the task at the canonical directory. Copy a reviewed source-only export from a pinned Git revision, excluding models, runtimes, state, receipts containing private data, credentials, hidden checks and unrelated files. Verify that required small files are actually copied (the task runner excludes large files and dependency folders). The owner verifies source hashes, allowed paths and initial tree.

Required fields:

| Field | Meaning |
|---|---|
| issue / milestone / claim | Unique work package, owner, nonoverlap confirmation |
| base SHA / input digest | Exact immutable source snapshot and relevant file hashes |
| objective / scope | Requirements, exclusions, allowed file paths, expected deliverable |
| interfaces | Existing APIs and schema constraints; prerequisite PR heads |
| public checks | Trusted commands and expected behavior; frozen before implementation |
| private acceptance reference | Reviewer-held evaluator version/hash, no hidden inputs in candidate context |
| budget | Time, attempts, permitted tools, resource class, idle margin, approved session slot |
| stop conditions | Cancellation, supervisor warning/abort, drift, ambiguity, failed or incomplete checks |
| handoff | Completed/remaining work, failure notes, exact candidate hash, rollback reference |

A frontier session near its quota limit records a CHECKPOINT/HANDOFF before changing ownership: baseline/branch/head, exact files changed, tests and failures, dependencies, remaining work and next smallest task. Do not infer ownership transfer just because an agent is silent. The owner confirms the claim is released and copies only a coherent snapshot; never overwrite ongoing edits or copy a partially written live state.

## 6. Execution procedure (after Release A)

1. Confirm owner approval of the T0 boundary and formal alpha; review [runtime interfaces](../runtime-interfaces.md), [safety policy](../safety-policy.md), [release procedure](../release-a-integration.md), and latest #29. Verify machine clearance, no engine or benchmark, no recovery barrier, sufficient admission, safe source export, exact task claim and frozen acceptance. No unauthorized live launch.
2. Keep the canonical checkout on the stable approved revision. Use only its managed launcher, with one machine-wide inference lease. Generate candidate output against the separate source snapshot. Do not start inference from a worktree.
3. Start with plan mode for uncertain scope. Prefer the existing `feature`, `tdd-fix`, `doc`, `repo-analysis` workflows; choose supervised mode for reviewed fixed tasks. Do not use detached/unattended autonomous execution at T0. Use the task runner instead of interactive editing for patch delivery. Direct interactive Hermes writes into its supplied workspace; it must never point to real project files.
4. Select the verified appropriate model via existing routing. Gemma is useful for bounded generation, not a verified tool-calling agent; Qwen Flash-Next is the current agent path. Intermediate models and broker live routing are not promoted merely by passing a stub or canary. Use deterministic tools for mechanical work. Avoid model switching and unnecessary prompts unless measured beneficial.
5. Inspect status and task events. Allow bounded correction only for legitimate public failures. Stop and return needs-review for reviewed verifier failure, unclear requirements, scope drift, time or attempt exhaustion, invalid evidence or hardware warnings. Cancel through managed commands, confirm process/port cleanup and lease settlement. Never clear a barrier automatically.
6. Export summary, patch, changed-file list and sanitized receipts. Verify allowed paths, candidate hashes, unchanged baseline and evaluator hashes. Candidate output is untrusted, including tests it wrote. Independently review diffs and use trusted tests on a reviewed disposable copy before executing candidate code; reject unsafe commands. T0 does not prevent same-user file/network access; use trusted inputs and reviewed code, no secrets, continuous attendance.
7. Reviewer tests exactly the candidate bytes, not an altered version. For a new task with reviewed verification, use the existing `--verification-script` option only after its applicable live acceptance and owner approval; do not rely on model-authored self-checks as independent acceptance. Otherwise independently score the candidate outside the model's execution loop. Verify negative controls and full relevant regressions. Failed/missing evidence cannot be accepted.
8. Lead imports the reviewed patch into a noncanonical topic worktree after inference stops. Run tests on the final integrated tree, open PR, obtain exact-head CI and independent reviewer verdict, then explicit owner approval. If base changed, rebase/review/reverify; never apply a stale patch to main. Do not let Athena push or apply directly. Record closure only when the issue's actual acceptance criteria are met.
9. Owner decides whether to promote to canonical checkout at a quiet point, after state backup, rollback SHA, clean lease/barrier/ports, required regression and live validation. Stop on any failure; retain prior stable build. Use the established release/rollback procedure, not a self-replacement script. A candidate modifying the execution path requires a separately reviewed launch plan.

### Illustrative operator command sequence

Not executed by this document; inspect actual CLI and paths on the accepted version. Source and verifier paths below are placeholders for owner-prepared trusted inputs. An approved task is not equivalent to an approved release.

```powershell
.\hermeslab.ps1 status
.\hermeslab.ps1 task submit --workflow tdd-fix --mode supervised `
  --source 'C:\AthenaScratch\pinned-source-only' `
  --objective 'Fix the scoped utility bug; edit only the named module; preserve tests.' `
  --accept 'python -B -m unittest discover -s tests'
# Review returned ID, scope and live authorization before running:
.\hermeslab.ps1 task show <task-id>
.\hermeslab.ps1 task run <task-id>
.\hermeslab.ps1 task show <task-id>
.\hermeslab.ps1 stop
.\hermeslab.ps1 status
```

Use an acceptance command that actually exists in the exported fixture. No `task apply --yes` in the self-development workflow; deliver a patch to the Lead instead. Workspace-only path restrictions are reviewer policy at T0, not OS-enforced confinement.

## 7. Evidence and productivity evaluation

Each task receives a candidate packet containing issue/claim, baseline/source hashes, candidate/patch hashes, permitted path report, public and independent test verdicts (with check version and counts), start/end UTC and elapsed monotonic durations where available, model/revision/configuration, actual requests, context and tokens, tool failures, retries, operator interventions, supervisor/cleanup evidence, unresolved concerns, independent reviewer and final promotion decision. Store raw local-only receipts under existing policy; publish sanitized summaries and references only. Do not alter historical receipts.

For comparison with frontier coding, freeze equivalent starting workspace, public specification, hidden evaluator and elapsed accounting. Use independent fresh tasks, not already solved fixtures. Follow [evaluation strategy](evaluation-strategy.md) and #22 paired baseline; no cloud comparator calls unless separately authorized. Compare:

- Accepted tasks / total elapsed hours (include all time from admission to final accepted verdict, and failed/cancelled attempts; state idle queue/review waiting separately).
- Hidden correctness, false accepts and false rejects; report incomplete or unavailable measurements.
- Operator review minutes, number of interventions, retry/escalation cost, runtime/physical I/O and cleanup outcomes.
- Candidate-to-merge and merge-to-canonical latency; no double counting stacked PRs or repeated test cases.

Start with three distinct D1/D2 tasks with independently frozen tests, including a deliberate negative control for the evaluator (not a live fault injection). Suggested pilot advancement gate: all three accepted by independent review, zero out-of-scope changes, zero supervisor warnings/aborts or unexplained cleanup failures, complete receipts, and no hidden-test miss. Report exact counts and elapsed times; small samples do not establish general reliability. If a failure occurs, record it, diagnose and revise the task class; use fresh tasks before claiming improvement. Queue more only when review capacity is available.

## 8. Milestone progression

| Accepted milestone | Scope of self-development | Acceptance required before expansion |
|---|---|---|
| M1 Operational Alpha | Attended D0/D1; bounded D2 pilot | Formal Release A, owner-accepted T0, independent review and patch-only handoff. |
| M2 Software Factory | Scoped D3 modules, spec-to-delivery improvements | Real independent pilot, delegation and verifier acceptance, broker dependencies. |
| M3 Efficient Intelligence | Resource-aware assignment by measured task-family latency/quality | Live broker, model and context/endurance acceptance; no unvalidated promotion. |
| M4 Autonomous Experimentation | Fixed evaluator, budgeted keep/discard trials on isolated pure targets | Accepted experiment contract, ledger integrity, reproducibility and evaluation custody. |
| M5 Research Laboratory | Evidence-backed architecture proposals and scientific replication | Accepted source provenance, claim/receipt links and human scientific review. |
| M6 Continuous Optimization | Controlled candidate branches, measured incremental improvements | #27/#28 gates, hardened isolation before unattended work, rollback, independent evaluation and human promotion. |

The release milestones are dependency gates, not a calendar; some workstreams can proceed in parallel offline. M1 does not imply the ability to assemble arbitrary subsystems or safely run forever. Do not introduce a second orchestration framework: reuse existing workflows/runner, Hermes delegation when accepted, the broker when active and the experiment engine when accepted.

## 9. Stop, rollback and knowledge reuse

If a task hits a quota handoff, time budget, unknown dependency, contradictory spec, denied permission, path violation, missing evidence, failed verification, lease issue, model misrouting or supervisor warning, stop at the smallest safe boundary; preserve receipts and candidate without promoting it. Escalate to the owner/reviewer when available. A hardware warning or uncertain cleanup ends the live slot. Do not retry through an alternative provider, lower resource limits or clear recovery state automatically.

After acceptance, a human may turn a successful procedure into a small reusable skill/task template: pin prerequisites, commands, failure conditions and validation, then review and version it. Do not automatically activate model-written skills or update trust policy. Record what improved and what failed. The stable version is the teacher/executor for the next candidate version, with independent acceptance between generations.

## 10. First pilot recommendation

Once M1 is accepted, the Lead chooses an unclaimed, non-sensitive pure utility or documentation/test-fixture work package from the existing milestone queue, ideally filling a specific already-reviewed scaffold rather than creating another overlapping PR. Freeze acceptance before the run. Give Athena a source-only snapshot and one clear goal; observe the attended session and produce a candidate-only PR through the Lead. Compare against the deterministic baseline or a frontier run if independently available. If successful, repeat on two fresh tasks. This is a proposal, not a claim or preauthorization of any existing issue.

Related: [strategic architecture](target-architecture.md), [workflows](workflows.md), [user guide](../user-guide.md), [evaluation](evaluation-strategy.md), [integration tracker #29](https://github.com/reverez/Athena/issues/29), [execution boundary #11](https://github.com/reverez/Athena/issues/11), [controlled optimization #28](https://github.com/reverez/Athena/issues/28). The advanced-search and promotion research in #80/#82 is complementary and remains separately gated.
