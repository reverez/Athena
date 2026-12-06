# Development and documentation workflow

Claude, Codex and ChatGPT/MCP may work across usage windows. Inspect latest manifest, journal, live processes and changed files before editing. Do not overwrite another developer's work, run overlapping large engines or change normal Hermes profiles. Keep handoffs compact; read focused documentation and exact receipts instead of loading the entire history.

## Sources of truth
Raw runs are immutable evidence. Derived reports may be regenerated with recorded methods. Manifest is recorded machine-readable state; journal is chronological; docs are curated design, usage and planned direction. New evidence may supersede earlier fields. Preserve historical failures and add corrections. Do not copy credentials, private prompts or unrelated files. Existing .gitignore is not a comprehensive guarantee; inspect before any publication.

## Change process
1. Select idea/roadmap item; define acceptance and abort conditions.
2. Inspect baseline and code, run relevant regressions.
3. Make small reversible changes, isolate experimental settings.
4. Run controlled experiment; preserve exact flags, raw response, timing, resource and verification records.
5. Report pass/fail/uncertainty, update manifest and append journal if implementation changed.
6. Update relevant documentation and ADR/idea state; do not rewrite history.
7. Confirm owned process cleanup or explicit session lease; leave reproducible next steps.

## Maintenance
Use relative links and focused Markdown. Architecture in architecture.md, operations in operations.md, evaluation in evaluation.md, research in research.md, priorities in roadmap.md. Add subdocuments when sections grow. Add ADR/idea records as necessary. Avoid giant duplicated handoffs. Documentation-only changes do not establish new runtime capabilities.

Definition of done: implementation present, relevant tests pass, failures retained, bounded resource use, independent quality gate, no safety bypass, verified cleanup/lease, accurate documentation and reproducibility. Ask user before destructive/unrelated changes, major new downloads or changing explicit constraints.

## GitHub coordination protocol

Use [issue #29](https://github.com/reverez/Athena/issues/29) for roadmap, ownership and integration
priority changes. Keep objectives and acceptance criteria on each issue. Keep ownership, progress
and transfers in its comments. Link implementation branches, PRs, CI, relevant ADRs and sanitized
receipts so any session can resume using the repository and tracker.

Prefix issue and PR comments with one of these message types and give the issue number.

| Type | When to post |
| --- | --- |
| CLAIM | Before editing. Name the session, branch, worktree, owned files and planned checks. |
| CHECKPOINT | After a meaningful change. Link the commit or PR and report actual results. |
| HANDOFF | When transferring work. State the recipient and where to resume. |
| BLOCKER | When a dependency, result or owner approval prevents progress. |
| INTERFACE | When agreeing on a shared API. Record signatures, owners, semantics and integration order. |
| REVIEW | When reviewing a PR. Record the exact head SHA, findings, checks and verdict. |
| DECISION | When changing scope, priorities or an architectural contract. Link the ADR if applicable. |
| COMPLETE | When linked evidence satisfies the issue's acceptance criteria and integration is verified. |

Use this template for checkpoints and handoffs. Omit detail already available at a link.

```text
## CHECKPOINT / HANDOFF — #ISSUE

From:
To:
Status:

Branch:
Worktree:
Latest commit:
Pull request:
Uncommitted changes:

Objective:
Completed:

Verification:
- Tests:
- Results:
- CI:
- Evidence:

Remaining:
Dependencies and blockers:
Files owned:
Next action:
Safety constraints:
```

At a transfer, first inspect each worktree's committed, staged, unstaged and untracked state and
check for a session still editing it. Preserve the files and history. Claim ownership on the
existing issue after the prior editor stops or explicitly transfers it. Resume from that recorded
checkpoint in an isolated worktree. Use only a separate branch for follow-up work while the prior
owner may still be active.

GitHub account identity is shared. Record independent review in a comment naming the reviewed
head and the reviewer session. The author addresses findings, and the reviewer or integrator
verifies the new head, CI and prerequisites. Record when independent review is unavailable and
keep the gate pending. The owner authorizes merges, release tags and deployments.
