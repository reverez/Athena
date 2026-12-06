# Software factory: Spec Kit adapter and offline Python CLI blueprint (S01, WP-03)

Status: **offline implementation, in review** (issue #13, branch `feat/software-factory`).
No live Spec Kit trial, inference or installation has been run. See [limitations](#limitations).

The `factory/` package is standard library only. It never starts engines, writes `state/`, uses the
network or installs anything. It reads the runtime (`hermeslab/`) and does not change it.

```powershell
python -B -m factory pin                                  # Spec Kit pin, licence, is `specify` on PATH
python -B -m factory templates <empty-dir>                # lightweight spec/plan/tasks templates
python -B -m factory assess <feature-dir>                 # lightweight-vs-comprehensive signals, size
python -B -m factory map <feature-dir> --out draft.json   # spec/plan/tasks -> task draft
python -B -m factory blueprint python-cli <empty-dir> --name word-stats
python -B -m unittest discover -s factory/tests -t . -v   # offline tests
```

## 1. Spec Kit review (pinned v1.4.8)

| Item | Finding | Source |
|---|---|---|
| Version pin | `specify-cli` 1.4.8, tag `v1.4.8` (tag object `c205618d…`), commit `4ffb98d96e958f51492544e31a6edeee2f029cfd`, published 2026-12-04 | GitHub API, tag ref |
| Licence | MIT, "Copyright GitHub, Inc.". Compatible with the [licensing policy](../licensing.md); no code or template text is copied here | `LICENSE` at the tag |
| Runtime | Python ≥ 3.11 plus 11 third-party packages (typer, click, rich, readchar, pyyaml, packaging, pathspec, json5, mcp, pydantic, lark), so it cannot be used without a download and an install | `pyproject.toml` at the tag |
| Offline use | The wheel bundles its core templates and commands ("so `specify init` works without network access"). Only the install itself needs the network | `pyproject.toml` comment |
| Windows | PowerShell helper scripts ship next to bash ones (`scripts/powershell/*.ps1`); the 5.1 deprecation in v1.4.7 is noted in the [atlas](../integrations/ecosystem-atlas.md) | tree at the tag |
| `hermes` integration | Installs skills **globally** to `~/.hermes/skills/speckit-<command>/`. Uninstall "removes every global `speckit-*` skill directory, even if edited". Workflow dispatch runs `hermes chat -Q … --format stream-json` | `docs/integrations/hermes.md` |
| `generic` integration | Writes command or skill files into a **project-local** `--commands-dir`; no agent CLI is required | `docs/integrations/generic.md` |
| Templates | spec 4,556, plan 3,770 and tasks 9,182 characters (≈ 4.4k tokens by chars/4). Tasks use `- [ ] T001 [P] [US1] description with path` | `templates/*.md` |

**Decision (proposed).** Adopt Spec Kit's **document format and method** now, without installing it.
`factory/speckit.py` reads Spec Kit `spec.md` / `plan.md` / `tasks.md` directly. If the owner approves a
trial install later, use the `generic` integration with a project-local `--commands-dir` inside an
isolated Hermes-Lab profile, **not** `--integration hermes`. That integration writes and deletes global
`~/.hermes/skills` and would bypass the lab's isolated agent homes. It would also send Spec Kit's own
dispatch through `hermes chat`, outside the lease-holding runtime. Keep the pin in
`factory/speckit-pin.json`. Upstream releases about weekly, so re-review before moving the pin.

**Overhead.** The upstream templates are about 17.5k characters before any content. The lightweight
templates in `factory/templates` are 2,260 characters, under a third of that (a test enforces this). They
keep the same headings and markers, so either format maps. `python -m factory assess` applies the
[workflow guide](../strategy/workflows.md) rule: use the full spec/plan/tasks only when at least two
signals hold. It also estimates what share of the context window the documents use. The wordfreq fixture
uses about 0.9% of a 65,536-token context. These are chars/4 estimates, not tokenizer counts.

## 2. Mapping to the task contract

From the Athena checkout, queue an existing feature with
`python -B -m hermeslab task submit --draft "C:\work\project\specs\001-feature" --source "C:\work\project"`.
The adapter reads the three Spec Kit Markdown files and creates a supervised task in a disposable
copy of the project. Run the task to collect context and reach the decomposition approval gate.
The task keeps the feature's relative document paths and the plan's acceptance commands.

### Reviewed requirement checks

Supply `--verification-script "C:\work\review\requirements.py"` with a Spec Kit draft or a
code-changing objective. Write and review the Python check before submitting it. The file
must live outside the source project. Use process exit status to report pass or failure.

Athena pins the verifier when creating the task. Visible acceptance commands run first.
The verifier then runs in a bounded job from a separate copy of the candidate. The runner
records the result and log under the task's step directory. A failed check sends the task
to review and preserves the candidate. It keeps the checker and its failure output outside
agent prompts and deliverables. These controls apply to trusted, reviewed checker and
candidate code running with the user's filesystem permissions.

The offline fixture suite replays both recorded parcel-ledger omissions and exercises
the parcel-ledger, shift-roster and sensor-refactor reference solutions through the runtime
gate. An attended comparison on new tasks is needed to measure false failures and elapsed time.

The factory produces a **task draft**: the exact arguments of the runtime's
`tasks.create(objective, workflow, steps, mode, source, acceptance, criteria, permissions)`. It never
writes `state/tasks`. The step shape is the same as `hermeslab.workflows._s`, and a test compares the two.

| Spec Kit | Workflow stage | `task.json` field |
|---|---|---|
| `spec.md` title + `plan.md` Summary | S1 | `objective` |
| `spec.md` `FR-/NFR-/SC-###` items and Given/When/Then scenarios, including wrapped text | S1 | `criteria` (strings) |
| `plan.md` "Acceptance Commands" (Athena extension) + `--accept` | S3/S7 | `acceptance` (`{kind: command, command, description}`), with **at least one required** |
| `tasks.md` open task `T###` | S4 | one `agent` step, id `t###`, `instructions` naming the task, phase, story and files |
| phase order | S4 | phases are barriers: a phase's first task depends on the previous phase |
| `[P]` | S4 | shares the last sequential task as its dependency. It still runs **sequentially** on the one engine |
| `(depends on T###)` | S4 | added to `depends_on` (forward references are rejected) |
| `[x]` done task | S4 | skipped; its dependants inherit its dependencies (`--include-done` maps it) |
| file paths in a task | S4/S5 | `allowed_files` (informational: the runner does not enforce it yet) |
| — | S7 | `verify` step after the leaf tasks, `fixes` = last task step; optional runtime self-check (`--self-check`) |
| — | S8 | `deliver` |

Safety properties:
- Every mapped task step has `from_decompose: true`, so the runner's existing **decomposition approval
  gate** applies in `plan` and `supervised` modes. A written task list is reviewed like a model-made plan.
- Permissions can only be tightened. A draft that sets `network`, `apply_to_source` or disables
  `workspace_only` fails validation.
- The mapper refuses: unfilled template placeholders, unresolved `[NEEDS CLARIFICATION]` (unless
  `--allow-unresolved`), duplicate or unknown task IDs, self-dependencies, forward dependencies,
  no open tasks and no acceptance commands. It validates dependencies before filtering out checked tasks.
- Name project-relative paths in tasks, using slashes or Windows backslashes. Put a path that contains spaces
  in quotes or backticks. The draft normalizes these paths to forward slashes and rejects recognized absolute
  paths and parent-directory traversal. Write each acceptance command as a backtick-delimited list item.

## 3. Offline Python CLI blueprint (`factory/blueprints/python-cli`)

The blueprint renders an 11-file project: an argparse CLI with exit codes 0/1/2, pure core functions,
JSON or table output, 10 unittest tests, `pyproject.toml` with `dependencies = []`, and
`scripts/check.py`. The check script parses every file for syntax without writing bytecode, runs
`unittest`, and runs `ruff`/`pytest` **only if already installed** (reported as skipped otherwise). It
never installs or fetches anything. Rendering refuses non-empty destinations, invalid names, Windows device
names, and package names that shadow the standard library or project directories such as `tests`.

## 4. Evidence (2026-12-06, native Windows, Python 3.14.3, worktree `feat/software-factory`)

- `python -B -m unittest discover -s factory/tests -t . -v`: **37 tests OK**. Every test fails on any
  socket connection attempt. The tests include a drift check against `hermeslab.workflows`, `tasks.create`,
  `runner.gate`/`ready_step`, the CLI `--accept` shape and `docs/runtime-interfaces.md`.
- The scratch smoke rendered `word-stats` into a temporary folder outside the repository.
  `scripts/check.py` printed "syntax: ok", "Ran 10 tests … OK" and "skipped (not installed, not fetched):
  pytest, ruff", then CHECK PASSED. `stats --json` on stdin returned
  `[{"file": "-", "lines": 2, "words": 3, "chars": 17}]`, a missing file exited 1 and an unknown command
  exited 2. Zero `.pyc`/`__pycache__` were left.
- `map` on the wordfreq fixture produced `inspect → t002 → {t003, t004} → t005 → verify → deliver`. The
  upstream-shape fixture parsed T001–T008 and ignored the example lines in its "Format" and
  "Dependencies" sections.
- `specify`, `ruff` and `pytest` are not on PATH. Nothing was installed.
- The follow-up regression suite passed 43 tests on Python 3.12.15 and 3.14.3, including wrapped Markdown,
  Windows paths, invalid dependency graphs and a fresh offline scratch render.

## Integrated runtime preview (6 December)

- Use `hermeslab task submit --draft <feature-folder> --source <project-folder>` to queue a
  supervised Spec Kit task. With `--run`, the runner pauses at the existing decomposition approval gate.
  Review the plan and acceptance commands before approving. This submission is not an authorization to run inference.
- The experimental model-written self-check remains opt-in (`--self-check`, one attempt). For
  independent requirements, supply `--verification-script <reviewed.py>` from outside the source
  folder instead. These options are mutually exclusive.
- The reviewed script is pinned before implementation. It runs on a disposable copy of the candidate;
  the candidate file-set and content digest are recorded with the verifier digest. Failed reviewed checks
  stop at needs-review without automatic model correction or private test feedback. Candidate or verifier
  drift blocks delivery and apply; submit a new task if the verified artifact must change.
- These checks detect ordinary integrity drift, not a hostile same-user process. The Windows resource
  sandbox does not enforce filesystem or network denial, and the operator must trust the checks and
  candidate. No live inference or Spec Kit installation was performed for this integration.

## Limitations

- **No live Spec Kit trial.** `specify init` was not run: it needs an approved install of the pinned
  version and its 11 dependencies. The WP-03 acceptance item "one small Build-mode task completes S1–S8"
  needs that approval and an attended inference run, so it is still open.
- The Spec Kit review uses upstream files read through the GitHub API at the tag. The generated
  Hermes skills and the PowerShell scripts were not executed.
- The mapped `allowed_files` list serves as agent instructions. Submission uses the existing
  copied-workspace controls and decomposition approval gate.
- Portable CI runs `python -B -m unittest discover -s factory/tests -t .`.
- CI uses Python 3.12. The adapter and blueprint require Python 3.11 or later.
- `assess` only counts the signals it can read from the documents. Time estimates and "user-facing
  interface" are left to the reviewer.

## First application pilot (#16)

The held-out `stockroom` pilot, the gap analysis for the full lifecycle, the bounded run protocol and the
`pilot-prepare` / `pilot-report` commands are described in [pilot.md](pilot.md).
