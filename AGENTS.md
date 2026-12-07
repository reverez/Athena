# Athena — instructions for coding agents (Codex, Claude and others)

> **Current implementation priority (7 December 2026):** use the [foundation-first execution order](docs/strategy/foundation-first-execution-order.md) and [master tracker #29](https://github.com/reverez/Athena/issues/29) before historical roadmap numbering. Preserve all existing release and safety gates.

Athena is a local-first autonomous engineering and research platform; its current operational layer is
Hermes-Lab (`hermeslab/` package, `hermeslab.ps1`). Mission and status: [README](README.md),
[status](docs/status.md), [roadmap](docs/roadmap.md). `CLAUDE.md` holds the same rules for Claude Code.

## Hard constraints
- Native Windows only: no WSL, Linux, Docker or cloud inference fallback. Local, loopback-only models.
- Protect the hardware: inference only through the supervised launcher/daemon holding the lease
  ([lease and recovery](docs/runtime-interfaces.md#inference-lease)); follow the
  [safety policy](docs/safety-policy.md). No raw storage queries.
- No expert pruning, duplicate weights, weakened approvals or unreviewed unrestricted generated code.
- Other agents may be working: inspect live processes and recently changed files first; never terminate
  processes you did not start; never start an experiment while a session or another run is live.

## Where things are
Source `hermeslab/`, `scripts/`; benchmarks `benchmarks/`; docs `docs/` ([index](docs/README.md));
state of record `manifest.json` and `reports/development-journal.md`; receipts `experiments/`.
Models, runtimes, `state/`, logs and agent homes are local-only and not in Git ([reproducibility](docs/reproducibility.md)).

## Commands (offline, safe anywhere)
```powershell
python -B scripts/Test-HermesLabRuntime.py
python -B scripts/Test-MultiFileTask.py --task all
python -B scripts/Check-DocLinks.py --warn-only
```
Live use (owner's machine, main checkout only): `.\hermeslab.ps1 status | selftest | start | stop` — see the [user guide](docs/user-guide.md).

## Working rules
- Branches, worktrees, shared files, commit and PR conventions: [Git workflow](docs/git-workflow.md).
  Live inference runs only from the main checkout; code in your own worktree.
- Process and definition of done: [contributing](docs/contributing.md). Record claims, checkpoints
  and reviews using the [GitHub coordination protocol](docs/contributing.md#github-coordination-protocol).
- Evidence: record actual flags, raw results and failures as new receipts; never overwrite old ones;
  update manifest, journal and docs when a milestone changes. Do not claim capability beyond receipts.
- Reuse first: prefer integrating existing open-source tools over new frameworks; propose architecture
  changes through [decisions](docs/decisions/README.md) and [ideas](docs/ideas/README.md).
- Never commit credentials, model weights, binaries, conversations or anything `.gitignore` excludes.
