# Git and multi-agent workflow

Repository: `github.com/reverez/Athena` (remote `origin`). Local checkout: the `Hermes-Lab` directory,
which also holds the local-only models, runtimes and state. Several Claude and Codex sessions work in
parallel; this page keeps them from colliding. Process rules in [contributing](contributing.md) still apply.
Record ownership, handoffs and exact-commit review evidence using the
[GitHub coordination protocol](contributing.md#github-coordination-protocol).

## Branches

| Branch | Purpose | Owner |
|---|---|---|
| `main` | stable integrated baseline; every commit passes CI | integrator (the owner, or a session the owner names) |
| `feat/operational-runtime` | runtime, lifecycle, Hermes integration, verification, tests (`hermeslab/`, `scripts/`) | operational session |
| `docs/strategic-architecture` | architecture, strategy, integration research, proposals (`docs/strategy/`, `docs/integrations/`, `docs/model-ecosystem/`, `docs/decisions/`, `docs/ideas/`) | documentation session |
| `feat/software-factory` | spec-driven multi-file engineering (proposed) | unassigned |
| `feat/experiment-engine` | autonomous experimentation (proposed) | unassigned |
| `research/model-ecosystem` | model evaluation and selection experiments (proposed) | unassigned |

Create a branch when work for it starts, from current `main`. Short-lived topic branches
(`fix/…`, `exp/…`) are fine; delete them after merge.

## Worktrees

The main checkout (`Hermes-Lab/`) is the **only** place live inference can run: `hermeslab/paths.py`
resolves `models/`, `runtimes/` and `state/` relative to the checkout, and those are not in Git. So:

- Code and documentation sessions work in their own worktree
  (`git worktree add ..\Athena-wt\<branch> -b <branch> main`), run offline tests there, and never start
  engines from a worktree.
- Live experiments run from the main checkout, on `main` or after the branch is merged or checked out
  there by the integrator, holding the [machine-wide inference lease](runtime-interfaces.md#inference-lease).
- Never switch the main checkout's branch while a session, daemon or experiment is running from it.

### Transition checkpoint (from shared directory to worktrees)

Until now all sessions edited the main checkout directly. At an agreed quiet point (no daemon, no
experiment, no session mid-edit): each session commits its pending work to `main` (or a branch), then
moves to its own worktree. Do not force running sessions to move.

## Shared files and interface contracts

Shared files need a short note in the commit message and should be changed in small edits, never
wholesale rewrites: `README.md`, `CLAUDE.md`, `AGENTS.md`, `manifest.json`, `.gitignore`,
`docs/README.md`, `docs/status.md`, `reports/development-journal.md`.
`manifest.json` and the journal are append/update-by-field. Runtime file ownership and state schemas
are defined in [runtime interfaces](runtime-interfaces.md); changes to those schemas need both the
runtime and documentation owners.

## Commits

Conventional style: `type(scope): summary` with types `feat`, `fix`, `docs`, `test`, `exp`
(experiment receipts), `chore`, `refactor`. Record actual flags and receipt paths in the body for
experimental changes. One logical change per commit. Never commit anything `.gitignore` excludes;
run `git status` and inspect `git diff --cached --stat` before committing.

## Pull requests

Open a PR from the branch to `main` using the template. A PR states what changed, which tests ran
(offline CI and any local hardware tests, with receipts), documentation touched and any shared files
edited. CI must be green. No force-push to `main`; no history rewriting of shared branches.

## Conflicts

Rebase your own branch on `main` before opening a PR; resolve conflicts in favour of the owner of the
area (table above). For shared files, keep both changes and reconcile wording. If two sessions need the
same file at the same time, the later one waits or hands the edit to the owner.

## Regression testing

- Portable (CI, Windows runner, no model): Python syntax, `Test-HermesLabRuntime.py`,
  `Test-ResourceSupervisor.py`, `Test-LauncherOwnership.py`, `Test-RepairRoutingState.py`,
  `Test-RestrictedStatements.py`, `Test-MultiFileTask.py --task all`, `Check-DocLinks.py` (advisory).
- Local hardware (owner's machine only, under the supervisor): `hermeslab selftest`, live sessions,
  benchmark arms, Hermes agent runs. Record receipts; never run these in CI.

## Releases

Tag `main` as `vMAJOR.MINOR.PATCH` (current state: v0.1) after release-readiness gates in
[release readiness](release-readiness.md) are met, with status, manifest and journal updated.

## Milestones

Athena milestones (GitHub milestones) and how they map onto the existing [roadmap](roadmap.md):

| Athena milestone | Scope | Roadmap mapping |
|---|---|---|
| M1 — Operational Alpha | safe native inference, persistent sessions, task management, Hermes integration, unified interface, independent verification | largely delivered by v0.1; remaining roadmap M1 (performance/stability), M2 (lifecycle), M5 (Hermes integration) |
| M2 — Software Factory | spec-driven development, repository analysis, multi-file engineering, coding-agent integration, templates, verified delivery | roadmap M3 (held-out multi-file intelligence) |
| M3 — Efficient Intelligence | intermediate models, resource-aware routing, context optimisation, acceleration, model selection | roadmap M1, M4 and the [model-ecosystem](model-ecosystem/README.md) workstream |
| M4 — Autonomous Experimentation | Autoresearch-style loops, experiment contracts, independent evaluators, simulation testing | roadmap M6 (proposed) |
| M5 — Research Laboratory | literature workflows, hypotheses, computational reproduction, validated reports | roadmap M6 (proposed) |
| M6 — Continuous Optimization | experiment search, long-horizon execution, controlled self-optimisation | roadmap M6 (proposed) |

The roadmap's numbering is unchanged; the documentation owner decides whether to merge the two schemes.
