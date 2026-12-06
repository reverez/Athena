# First software factory pilot: gap analysis and bounded protocol (#16)

Status: **prepared offline, not run.** The live pilot needs the corrected integration baseline (#58)
promoted, the Phase 0 / A09 live gates, a smaller supervised pilot with a budget gate (step 4 below), and the
owner's approval for each attended single-lease run from the canonical checkout. Nothing here starts an
engine or runs inference.

This plan builds on the factory and reviewed verification in the corrected #58 baseline and rebuilds none of it: the Spec Kit adapter
(`factory map`), `task submit --draft`, the decomposition approval gate, the pinned reviewed verifier on a
disposable copy, digest-bound delivery and apply, and the `python-cli` blueprint.

## 1. Lifecycle coverage

| # | Stage | Existing mechanism (reused) | Gap | Pilot handling |
|---|---|---|---|---|
| 1 | Requirements | — | none: the held-out `REQUIREMENTS.md` is the input | `factory pilot-prepare` |
| 2 | Technical specification | Spec Kit `spec.md` layout, `factory/templates` | **G1** no runtime step turns requirements into Spec Kit documents | stage A task (below) |
| 3 | Architecture and plan | Spec Kit `plan.md` layout, `factory assess` | G1 | stage A |
| 4 | Task decomposition | Spec Kit `tasks.md`, `factory map`, `submit --draft` refuses invalid drafts | G1; the applied documents need an explicit apply | stage A → `task apply` → stage B |
| 5 | Multi-file implementation | one Hermes agent step per task (`from_decompose`, approval gate) | **G2** `allowed_files` is informational | record changed files in the scorecard; review |
| 6 | Automated tests | agent writes tests; visible acceptance `python -B scripts/check.py` with the correction loop | — | — |
| 7 | Independent verification | `--verification-script` → pinned `checks.py` on a disposable copy; failure stops at review with no feedback to the agent | **G3** the held-out checker lives in the same user's filesystem | outside-repo project, transcript audit, verifier copy from outside the repo |
| 8 | Documentation | README written by the agent | not checked beyond command coverage | hidden README check plus the manual rubric |
| 9 | Packaging and reproducible execution | blueprint `pyproject.toml`; stdlib `zipapp` (no installs) | — | a hidden check builds and runs `dist/stockroom.pyz` without the project on `PYTHONPATH` |
| 10 | Delivery and evidence | `deliver` (patch, changed files, digest check); explicit `task apply` | **G4** no per-run scorecard across tasks | `factory pilot-report` (added here, read-only) |

### Remaining functionality, in priority order

- **G1. Requirements to specification (shared runner, Lead Engineer decision).** Today
  `submit --draft` needs finished `spec.md`, `plan.md` and `tasks.md`, and nothing in the runtime writes them.
  The pilot uses two existing tasks (A: author the documents; B: build from them). Proposed follow-up: a
  `spec` workflow, i.e. generate spec, plan and tasks, then a deterministic `factory map` validation, then
  the existing decomposition gate, then expand the task graph in place the way `decompose execute=True`
  already does. That removes the manual `task apply` between A and B. Change it only with evidence
  from this pilot, because it touches `workflows.py`/`runner.py`. Spec Kit's own `specify` commands stay gated on install approval.
- **G2. `allowed_files` enforcement (Runtime).** Mapped tasks list their files, but the runner does not
  stop edits elsewhere. The scorecard reports the delivered changed files, and the reviewer compares
  them with `tasks.md`. Enforce it only if the pilot shows out-of-scope edits.
- **G3. Held-out integrity on a single-user machine (known limitation, #11).** The pinned verifier is kept
  outside the task tree (#58 moved it to the runtime's held-out folder). The Hermes terminal tool still runs
  with the user's filesystem permissions, and live runs happen in the canonical checkout, which contains
  `benchmarks/factory-pilot/`, including the reference and the checks. **This is not a blind benchmark.**
  The checks are held out of the workspace and the prompts, not kept confidential. A transcript audit can
  detect some accesses, but it is not confidentiality. Report results with that caveat.
- **G4. Run scorecard (done in this change, factory-owned).**
  `python -m factory pilot-report --stage-a A --stage-b B` only reads the task folders and the pinned verifier.
  - **Pilot success** requires all three:
    - Stage A completed with its visible acceptance;
    - Stage B is a verified completion;
    - Stage B's baseline holds byte-identical copies of the spec, plan and tasks that Stage A delivered, and
      Stage B started after Stage A finished (source lineage).

    A missing or failed Stage A, or an unrelated one, fails the run. So does the same task given twice, or a stage
    without valid start and end events. `--spec-folder` defaults to `specs/001-stockroom` and must be a
    nonempty relative path.
  - **Evidence levels.** The report does not trust recorded booleans. It recomputes the pinned verifier's
    SHA-256 and the candidate digest of the task workspace, and classifies the proof as one of:
    - `reverified`, which is the only level that counts;
    - `recorded` (the verifier could not be read);
    - `stale` (a digest changed);
    - `malformed`;
    - `failed`;
    - `absent`.

    The hidden score is reported separately as `recorded_hidden_score`. It comes from the verifier's own log
    and is not a reverification.
  - **Time:**
    - `end_to_end_wall_seconds` (first Stage A event to last Stage B event, including the gap);
    - `summed_task_wall_seconds`;
    - `between_tasks_seconds`;
    - approval waiting and model-step time.
    - Without valid events the times are reported as `"unavailable"`, never as 0.
  - **Other counts:** approvals, extra runner starts and operator-logged manual interventions; failed
    attempts with reasons, corrections, escalations and interruptions; and the changed files.
- **Hermes reuse (#15).** Native delegation, goals, Kanban and checkpoints exist in the installed Hermes.
  They stay off for this pilot until the profile and broker contract (#17) lands. Each step already runs one
  Hermes agent. No alternative coding worker is added: that needs a measured limitation first.

## 2. The held-out pilot: `stockroom` v1

`benchmarks/factory-pilot/stockroom/` is an original workshop inventory CLI. The project has:
- exact decimal quantities with per-unit display rules;
- storage locations and alphabetical multi-location issue;
- atomic stores and failed commands that leave the store unchanged;
- a signed stocktake log, a reorder report with multiple-of-order rounding and all-or-nothing CSV import;
- a global movement sequence and a single-file `zipapp` build.

It needs several modules, real error handling and packaging, which is more than a single-function task.

| Part | Content |
|---|---|
| `REQUIREMENTS.md` | the only input the agent sees: 9 commands, exact output and error formats, deliverables |
| `acceptance/checks.py` | 29 independent black-box checks (subprocesses, temporary folders, standard library). They cover the behaviour rules, the unchanged-store-on-failure guarantee, the `.pyz` build run without the project on the path, the candidate's own test suite (≥ 10 tests), README coverage, ≥ 3 modules and standard-library-only imports |
| `reference/` | my 7-module solution with 13 unit tests, a README and `scripts/build.py`. It is used only to validate the checker |
| `reference-mutants.json` | 9 plausible defects. Each fails at least one behavioural hidden check (not just the project's own tests) |

Validation (no model): `python -B benchmarks/factory-pilot/validate.py stockroom --runtime`. The reference
passes 29/29, every mutant is caught, and the reference and one mutant also go through the real
`tasks.create(..., verifier_script=...)` and `runner.run` gate in temporary state. The reference is
delivered; the mutant stops at `needs-review` with no patch. The checker path never appears in the
agent-visible criteria. See the receipt in the PR.

## 3. Bounded pilot protocol (for after authorisation)

Run from the canonical checkout, attended, with one lease and no other engine. Each step names its operator.

1. **Prepare** (offline). Use a folder outside the Athena checkout, for example `C:\work\pilot`:
   `python -B -m factory pilot-prepare stockroom C:\work\pilot\stockroom`. This renders the blueprint, then
   adds `REQUIREMENTS.md`, the templates and the public structure check `check_docs.py`
   under `specs/_templates/`. Then `git init`, commit, and record the commit.
   Copy `acceptance/checks.py` to `C:\work\pilot-review\checks.py` and record its SHA-256.
2. **Stage A, specification** (stages 2–4).
   ```powershell
   python -B -m hermeslab task submit --workflow feature --source C:\work\pilot\stockroom --objective "From REQUIREMENTS.md write specs/001-stockroom/spec.md, plan.md and tasks.md in the layout of specs/_templates. Cover every requirement as FR items; the plan names every module and has an Acceptance Commands section containing python -B scripts/check.py; tasks name exact files, put tests before code, and end with README and scripts/build.py tasks. Do not write code." --accept "python -B specs/_templates/check_docs.py specs/001-stockroom"
   ```
   Then run it, review the documents, and `task apply` (logged as a manual intervention).
3. **Stage B, build.**
   `python -B -m hermeslab task submit --draft C:\work\pilot\stockroom\specs\001-stockroom --source C:\work\pilot\stockroom --verification-script C:\work\pilot-review\checks.py --run`.
   If the draft is refused, that is a stage A failure: record it, fix by a new stage A task, and never by
   hand-editing the documents. Approve the decomposition gate after reviewing the mapped tasks.
4. **Budget and abort.**
   - First run a **smaller supervised pilot**: Stage A only, plus Stage B stopped at the decomposition
     gate. Its measured times and turn use set the budget gate.
   - Do not authorise the full build budget (an upper bound of 6 h, 14 turns per step, 6 runner starts and
     3 manual interventions in `pilot.json`) until the owner has reviewed that result.
   - Abort on a supervisor abort, a lease or cleanup failure, or any read of the held-out paths.
   - Stop the run, never retry it, when the hidden verifier fails. Record the score and the preserved candidate.
5. **Evidence.**
   - `python -B -m factory pilot-report --stage-a <A task folder> --stage-b <B task folder> --operator-log operator.json --out scorecard.json`.
   - Audit the Hermes transcript for any access to `factory-pilot`, `acceptance` or `checks.py`.
   - Manual quality rubric, scored 1–3 per item: module cohesion, test meaningfulness, error handling, README accuracy and code clarity.
   - Store the hash-recorded deliverables and the receipt under `experiments/`, then update #16.
6. **Report:**
   - verified completion and the hidden score;
   - elapsed time split into model, verification and waiting;
   - interventions, failures and recovery, and the rubric.

   Do not claim comparison with frontier agents unless a matched paired baseline (#22) is run.

## Limitations

- One application and one run: this shows the workflow is possible, not how reliable it is.
- The checker cannot judge design quality. That stays a manual rubric.
- Stage A acceptance only checks that the documents exist and are filled. Their real validation is the
  `submit --draft` mapping refusal plus human review at the decomposition gate.
- `validate.py` uses deterministic steps only, so it validates the checker and the gate, not a model.
- Python 3.12 evidence: `benchmarks/factory-pilot/stockroom/receipts/` holds the validation receipt. It
  records the git head, interpreter version and the hashes of the checker, reference, mutants and requirements.
