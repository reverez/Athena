# Athena development operating model

Effective 6 December 2026. This is the provider-neutral organization adopted by the owner for the current release effort. It supplements [Git workflow](git-workflow.md), [contributing](contributing.md), [release readiness](release-readiness.md) and the canonical [coordination issue #29](https://github.com/reverez/Athena/issues/29). The detailed issue-message protocol is proposed in [PR #37](https://github.com/reverez/Athena/pull/37); preserve that work rather than duplicate its templates. This page defines roles, decision rights, workload limits and gates, not runtime architecture or authorization.

## 1. Division of responsibility

| Role | Responsibilities | Prohibited or gated |
|---|---|---|
| Project owner | Product objectives, significant tradeoffs, merge and release authorization, live-run slots, downloads, security changes | No implicit approval from a review or CI result |
| ChatGPT (independent reviewer and strategic coordinator) | Requirements and priorities, architecture/research decisions within owner scope, exact-SHA source and CI review, evidence assessment, GitHub coordination, focused corrective requests | Does not independently approve code it implemented; no unapproved merges/live execution; no claims of local test execution from source review alone |
| Lead Engineer & Release (Claude or Codex) | Runtime implementation, dependency graph, shared files, integration, CI and release preparation; delegates bounded assignments through issues | Cannot approve own implementation as independent review; no unapproved merge, release or live slot |
| Testing & Validation (Claude or Codex) | Execute targeted regressions and reproduce defects assigned by lead/reviewer; capture commands, interpreter, SHA, results, failure output | Not a second architecture/review department; no real system-process termination tests or resource-intensive tests during a live benchmark |
| Inference Optimization | Model/engine performance implementations, measurements and experiment receipts; one approved live operator at a time | No autonomous follow-on live experiments or default promotion |
| Software Factory | Spec-driven engineering, reusable blueprints, candidate and verifier integration, bounded application pilot | No unilateral shared runtime edits; no blind evaluation claim without isolation |
| Autonomous Experimentation | Experiment contracts, ledger, deterministic optimization pilots, independent evaluator tooling | No model-driven or unattended experiment before relevant safety and budget gates |
| Project Management | Existing session retained for bounded reconciliation only | ChatGPT normally owns coordination; no duplicate tracking or implementation |

These are roles, not persistent compute processes. Claude and Codex are interchangeable implementation providers. The lead may delegate within supported tooling; a GitHub comment is not an automatic agent invocation. The owner relays assignments when needed.

## 2. State and workload

The repository and tracker hold durable state, not chat history. Read #29, the issue, exact PR head, changed files and relevant evidence before broad exploration. Use GitHub issues for acceptance criteria; PRs and commits for implementation; CI and sanitized receipts for evidence; ADRs for enduring technical decisions. Local worktrees hold pending work and are not proof of published changes.

Default: one lead and at most one additional substantial implementation stream; short targeted validation bursts as needed. The lead may increase concurrency only for genuinely independent work and a quiet resource envelope. During a live inference matrix, stop resource-heavy local testing and use hosted CI. When an assignment is complete, publish a checkpoint, hand off dependencies and enter standby. Do not consume Claude allowance on repeated independent reviews, broad status scans or speculative research. ChatGPT handles review and strategy; use Codex for implementation when Claude allowance is exhausted. No automatic background execution, quota circumvention or unapproved paid services.

## 3. Work lifecycle

1. **Select:** lead/reviewer identifies the highest-value unblocked issue from the release critical path; owner approves material scope changes.
2. **Claim:** one owner per issue/owned file set. Record branch/worktree, allowed edits, dependencies, acceptance, tests and safety constraints. Inspect existing staged, unstaged and untracked changes before transfer.
3. **Implement:** isolated worktree and focused commits. Preserve history; use normal merges for published branch updates rather than force-push. Coordinate shared contracts and files (especially CI, AGENTS.md, docs index, manifest and journal).
4. **Verify:** implementer runs risk-proportionate tests, including failure cases and regression/mutation checks when useful. Distinguish reported results, independently observed CI, executed reproductions and live evidence. Never run live inference from a worktree.
5. **Review:** ChatGPT independently inspects the exact SHA and relevant actual evidence, posts findings and verdict on the PR. For a change, inspect the corrective delta and rerun necessary checks. Review approval is for the specified scope and SHA, not permission to merge or launch.
6. **Integrate:** lead establishes dependency order, checks current base/head, resolves conflicts without deleting unrelated tests and obtains CI on the integrated candidate. Owner authorizes merge. Any material changes invalidate the affected review; require targeted re-review. Preserve source-PR provenance before closing superseded PRs.
7. **Accept:** close an issue only after acceptance criteria and integrated evidence are linked. An offline implementation, green CI or an approved PR alone is not a live capability. Record release evidence, rollback and remaining limitations.
8. **Checkpoint/standby:** publish exact head, PR, tests, worktree status, next action, blockers and ownership transfer. Stop work rather than starting an unassigned optional task.

Use the existing CLAIM / CHECKPOINT / HANDOFF / BLOCKER / INTERFACE / REVIEW / DECISION / COMPLETE messages in #29 and issue/PR comments. A review package contains the exact SHA, baseline, changed files, implementation summary, actual test commands/results, CI URL, unresolved criteria, safety limitations and any decisions needed. Keep it concise.

## 4. Review and release gates

GitHub identities are shared, so formal account-level independence is not established. A procedural verdict in a PR comment is the quality gate; the lead must not merge a change-requested or unreviewed head merely because GitHub allows it. Record the reviewer/session and scope. When the reviewer authors an implementation or documentation change, the lead/another independent reviewer must review it; do not self-approve.

Separate source-review acceptance, CI acceptance, integrated acceptance, operational live validation and release authorization. Treat a failed, skipped or missing test as such, not as a pass. For stacked PRs, preserve exact dependency commits; retarget after the prerequisite is integrated, reconcile shared files and repeat CI before merge. Review material conflict resolutions. No fixed completion percentages.

## 5. Live-run ownership and quiet-host policy

Native Windows, local-only inference, one canonical checkout, one machine-wide lease, no raw NVMe diagnostics or arbitrary termination of unrelated user processes. All live inference or resource-intensive experiments require explicit owner authorization and the established admission, supervisor, cleanup, receipt and recovery rules. Do not weaken admission limits, change live checkout or start another workload to accelerate delivery.

A free lease between arms is NOT completion of a matrix. Release the quiet-host hold only after the live operator reports all arms accounted for, matrix terminated, no active lease or recovery barrier, no engine processes, ports closed and an appropriate fresh resource preflight. If cleanup is unverified, leave the barrier in place. A skipped arm is not a completed arm. Hosted CI and remote source review may continue while the laptop is reserved. Do not automatically advance to another live plan without a separate approval.

## 6. Current release priorities (snapshot, not a second tracker)

As of the 6 December review checkpoint, the integrated #58 candidate is source-reviewed and CI green at 578cffd, but not merged. #65 and #71 are approved offline; #59/#69 need integrated pilot CI and integrity-level reporting. #64, #67, #68 and #72 have review dispositions on their PRs. PB-1 is reported active; Testing & Validation is held, Autonomous Experimentation and Project Management are in standby. The dynamic queue belongs on #29, not in this page.

Deploy the supervised Release A before expanding optional functionality: finish PB-1 safely, integrate approved changes with owner authorization, complete the execution-boundary decision (#11), run the attended interactive validation (#4), and complete release evidence and authorization (#12). A disposable-workspace alpha is not a hardened sandbox. Keep broker activation, model-driven experimentation, real cache calibration and the Software Factory live pilot behind their own acceptance/approval gates. Prioritize independently verified useful work per elapsed time rather than token throughput alone.

## 7. Provider transfer

When usage expires, the receiving provider checks the tracker and actual remote/local branch state, verifies the prior editor has stopped or transferred ownership, preserves all pending changes, posts a HANDOFF/CLAIM, then resumes the next exact engineering action. Do not reset or recreate a working implementation, and do not start duplicate sessions. If a tool or review capability is unavailable, record that limitation rather than inventing execution or approval.
