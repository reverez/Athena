# D1 pilot `d1-schema-index`: runbook

**Status: prepared, not run.** Nothing in this directory has run against a model. Running it is a live
self-development pilot, so it waits for the owner (decision 2 in `reports/lead-checkpoint-20261207.md`).

## The task

Athena gets a source-only snapshot of 15 files at `e8ee0df` and one goal: add a `## Receipt schema identifiers`
section to `docs/runtime-interfaces.md`. The section holds a table with one row for each of the 14 `athena.*`
receipt and record schema identifiers: the identifier, its defining file and a one-sentence purpose. This is
a real gap: the identifiers are spread over the factory, pipeline, settlement, export and EXP-12 modules, and
no document lists them.

| | |
|---|---|
| Lane | D1 (documentation only; one writable file) |
| Issue / claim | #28 O02 / `lead-selfdev-pilot-d1` |
| Workflow | `feature`, supervised, one agent attempt, `max_agent_turns` 10, network off, `apply_to_source` off |
| Budget | 20 minutes target, 30 hard |
| Public check (seen by the agent) | `schema-section-present`: the heading occurs exactly once |
| Held-out verifier (never exported) | `verifier/checks.py` |
| Distractors | `factory/scope_history.py` and `factory/scope_task.py` define no identifiers; `hermeslab/experiments/{ledger,spec}.py` define `hermeslab.*` identifiers, which the objective excludes |

The pins are in `pins.json`. Regenerate and check them with
`python -B benchmarks/selfdev_pilot_packs/d1_schema_index/build.py --repo <absolute repo>`, which recomputes
every input from Git and fails if a committed file differs.

## What the verifier decides, and what it leaves to review

The verifier passes only when all of these hold:
- the other 14 source files are byte-identical to the snapshot;
- the document is changed, and outside the one new section its 99 non-blank lines are unchanged and in order;
- the table has exactly the 14 identifiers, no duplicates, the exact defining file for each, and a purpose of
  8 to 200 characters that does not repeat the identifier.

It drops the workspace from `sys.path` before its own imports (see the finding below).

These need a person:
- whether each purpose sentence is accurate;
- whether the introductory sentence is accurate;
- whether the section sits at the end of the document, as the objective asks. The verifier also accepts other
  positions.

### Offline controls

`test_pack.py` has 12 tests and does not run a model. It runs the verifier with the command
`hermeslab.runner.independent_verify` uses, and the tests also check that command against the runner's source.

The verifier passes:
- a reference solution, built from an independent scan of the snapshot;
- the same solution with CRLF line endings;
- the section placed mid-document.

It fails:
- the untouched snapshot (the evaluator negative control);
- a missing row;
- an extra `hermeslab.*` row;
- a duplicate row;
- a wrong defining file;
- a purpose that is too short or repeats the identifier;
- a two-cell row;
- cells that are not code spans;
- a table without a separator;
- an edited or deleted line outside the section;
- a second heading, or a different heading;
- an edited source file;
- a workspace `hashlib.py`, `re.py` or `pathlib.py` that prints a pass.

Each of the verifier's 14 checks was disabled in turn. The behavioural controls alone (pin tests excluded)
caught every one.

### Finding: the workspace can stand in for the verifier's modules

`independent_verify` runs the held-out script with `sys.path.insert(0, os.getcwd())`, and the current
directory is the copy of the candidate workspace. A file such as `hashlib.py` in the workspace is therefore
imported in place of the standard library module, and it can print a pass and exit 0. The controls showed
exactly that, before this verifier began removing the workspace from `sys.path`.

Every independent verifier is exposed until the runner stops putting the workspace ahead of the standard
library. The runner fix is PR #139, which appends the workspace instead. Until then, the attempt still becomes ineligible: the step-scope
history review refuses any file outside the agent's allowed paths.

## Preconditions (all required before `start`)

1. **Owner authorization:** the owner authorizes this pilot and a live slot, and accepts the T0 scope
   (`docs/execution-boundary.md` §3). It runs only from the canonical checkout, under one inference lease,
   with the existing supervisor and hardware safeguards.
2. **Reviewer:** an independent reviewer reads `pack.json`, `policy.json`, `registry.json` and the verifier.
   `private_reference.json` names `lead-self-review` today. If the owner wants a different reviewer id, change
   `REVIEWER_ID` in `build.py`, rebuild with `--write`, and use the new pins.
3. **Base commit:** the canonical checkout's object store contains `e8ee0df`. The capture reads Git objects,
   not the working tree, so the checked-out branch does not matter.
4. **Pins kept apart:** keep `pack_sha256` and `registry_sha256` outside the custody directory, for example in
   the #29 thread.
5. **Directories:**
   - one new, empty custody directory `C`, outside `state\tasks`, the repository and the scratch parent;
   - one scratch parent `S`, outside the repository.

## Steps

Every command runs from the canonical checkout root. `P` is
`benchmarks\selfdev_pilot_packs\d1_schema_index`.

| # | Who | Command | Stop if |
|---|---|---|---|
| 1 | Lead | `python -B P\build.py --repo <repo>` | stale input or pins differ from the retained pins |
| 2 | Lead | `python -B benchmarks\selfdev_pipeline\pilot.py start --custody C --pack P\pack.json --pack-sha256 <pack_sha256> --policy P\policy.json --registry P\registry.json --registry-sha256 <registry_sha256> --private-reference P\private_reference.json --repo <repo> --git <absolute git.exe> --scratch S` | any refusal |
| 3 | Lead | `python -B benchmarks\selfdev_pipeline\pilot.py create --custody C --verifier P\verifier\checks.py` and note the task id | any refusal |
| 4 | Operator | `python -B -m hermeslab task run <id>`; the run stops at the decomposition gate | the task does not stop at the gate, or the supervisor warns |
| 5 | Lead | `python -B benchmarks\selfdev_pipeline\pilot.py gate --custody C --verifier P\verifier\checks.py` | any refusal |
| 6 | Operator | `python -B -m hermeslab task approve <id>` and run to completion | supervisor warning or abort, or the time limit |
| 7 | Lead | `python -B benchmarks\selfdev_pipeline\pilot.py review --custody C --verifier P\verifier\checks.py` | any refusal: the attempt is ineligible |
| 8 | Lead | `python -B benchmarks\selfdev_pipeline\pilot.py settle --custody C --verifier P\verifier\checks.py --python-executable <interpreter the verify step used>` | any refusal |
| 9 | Reviewer | read the patch in the deliverables against "What the verifier decides" above | a purpose that is inaccurate |

Stop conditions are the pack's: supervisor warning or abort, an uncertain cleanup, scope or baseline drift,
failed independent verification, operator cancellation, time or attempt exhaustion, and an ambiguous objective.
On any stop, cancel the task (`python -B -m hermeslab task cancel <id>`) and preserve `C`, `S` and the task
directory as evidence. Nothing is applied to source: `apply_to_source` is off. Any merge of the patch is a
separate, ordinary PR.

## What a result would and would not show

**If it succeeds:** one attended D1 task, completed under the frozen plan, in scope, and passing a held-out
check.

**It would not show:**
- unattended operation;
- code-change ability (D2 and above);
- reliability across tasks;
- the safety of the agent path, which has no job object and no isolation, and which EXP-12 does not probe yet.

Record the outcome either way, as a failure if the run fails. The methodology asks for three distinct D1/D2
tasks with frozen tests; this is the first.
