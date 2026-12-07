# Original multi-file engineering tasks

Held-out tasks written for Hermes-Lab (not derived from AstraFlow or public benchmarks). Each task is a
small Python package with a spec (`TASK.md`) the agent must follow; visible tests cover only part of it.

| Task | Kind | Files to change | Hidden checks | Partial-fix mutants |
|---|---|---|---|---|
| parcel-ledger | multi-module bug fix (units, parse, report) | 3 | 13 | 3 |
| shift-roster | new module (`roster/conflicts.py`) + export | 2 | 12 | 3 |
| sensor-refactor | cross-file refactor into new `sensors/convert.py` + fixes | 4 | 13 | 3 |
| library-fines | bug fix (grace, cap, error message) + new `loans/report.py` (plural, format, tie order) | 3 | 13 | 5 |
| ticket-quote | parser fix (comments, case, sums, exact errors) + new `tickets/pricing.py` (family deal, day price, floored group discount) | 3 | 15 | 6 |
| meter-billing | multi-module bug fix (line-numbered parse errors and duplicates, day-ordered usage with register rollover, marginal tariff with half-up cents, sorted invoice) | 4 | 15 | 5 |
| stock-reorder | new module (`stock/reorder.py`) + export: exact ceiling target, back-orders, pack rounding up, discontinued items, cover order with infinite cover for zero demand | 2 | 15 | 5 |
| room-booking | API contract change (tuple span becomes a frozen `Span` dataclass; every caller updated) + interacting ledger bugs (inclusive capacity, half-open overlap, cancel frees the slot, ids never reused, exact errors in order) and a sorted report | 4 | 18 | 6 |
| ingest-analysis | repository analysis: answers file (`analysis.json`) on a seven-module pipeline — layered default, exception rewrapping, call chain, lazy import cycle, dead functions despite a dispatch table, the function behind a duplicate, current output count | 1 (answers) | 7 | 5 |

`meter-billing` and `stock-reorder` were added on 2026-12-06 and have no live runs yet. Both include
exactness traps that plausible solutions miss: float rounding of a half cent (75.635) and a float
ceiling (29/7 × 7 days computes as 29.000000000000004).

`room-booking` was added on 2026-12-06 and has no live runs yet. Its API change is enforced by
behaviour: a `NamedTuple` that keeps old tuple callers working is a plausible partial fix and fails the
hidden checks. Its fixture passes 1/18 hidden checks.

`ingest-analysis` (2026-12-06, no live runs) is the first repository-analysis task: the agent changes no
code and writes exact answers. Its `task.json` sets `"prompt": "analysis"`, so the Hermes runner uses prompt
`analysis-1` instead of the repair prompt v2 (unchanged; pinned by `scripts/Test-MultiFileTaskPrompt.py`).

Layout per task: `fixture/` (copied into the agent's disposable workspace), `hidden_test.py` (never
copied; reports `N/M hidden checks passed`, every check independent), `reference/` (my solution,
overlaid on the fixture for validation only), `reference-mutants/` (plausible partial fixes that pass
the visible tests and must fail the hidden checks), `task.json` (package, editable and protected files,
turn budget).

`sensor-refactor` verifies the refactor by behaviour: the hidden check replaces `to_celsius` with a
stand-in and requires both modules to follow it, so leftover conversion arithmetic fails.

Validate without a model (must print `9/9 tasks valid`; a mutant that fails the public tests makes its
task invalid, because the hidden checks must be what catches it):

    python -B scripts/Test-MultiFileTask.py --task all

Run one through the full Hermes agent under the supervisor:

    python -B scripts/Invoke-StrataThroughput.py dflash2 --context 65536 --kv q4_0 --ram-budget-gib auto --suite hermes-multifile --task shift-roster --max-runtime-s 2700

A pass requires Hermes exit 0, public and hidden green, protected files unchanged and no changes outside
the editable list. Generated code is reviewed manually and hash-recorded in the run's `review.json`.
Never tune a task on its own results; new variants get a new task id or version.

Receipts with `harness_version: 2` use a Windows Job Object for Hermes and its descendants.
The prompts and scoring rules retain their existing versions. Earlier receipts preserve the
original run conditions. RAM and process-overlap measurements may differ with job containment.

`library-fines` and `ticket-quote` were written after the requirement self-check was designed and are used to evaluate it; they were never used to tune the self-check prompt. Evaluate through the v0.1 runtime (scores hidden checks before and after the self-check from the same run):

    python -B scripts/Eval-SelfCheck.py --task library-fines

## Content pins for paired studies

`scripts/Pin-MultiFileTask.py` prints each task's `workspace_sha256` (the `fixture/` tree), `spec_sha256`
(`TASK.md`) and `evaluator_sha256` (`hidden_test.py` and `task.json` only), the three pins a paired RIEF
manifest pair takes (#22, #78). The evaluator pin covers the grader's content only: the runner, scoring
harness, command line, Python environment and model must be pinned separately in the study manifest.

The pins identify text. A pinned tree may hold only regular UTF-8 text files; links, junctions, non-regular
files, binary content, `__pycache__` and `*.pyc` are refused, never skipped. The canonical form replaces
CRLF with LF, so a commit gives the same pins on Windows and in CI; `workspace_bytes_sha256` records the raw
bytes of one checkout, which differ between checkouts.

Verification is against a frozen pin file (`--json` output recorded for a study by an independent reviewer),
never against the current fixture alone:

    python -B scripts/Pin-MultiFileTask.py --check-pins FROZEN.json
    python -B scripts/Pin-MultiFileTask.py --task <id> --verify-workspace <copy> --pins FROZEN.json

`--verify-workspace` fails if either the copied workspace or the current fixture differs from the frozen
pin. `--check-pins` over all tasks also requires the task set to match the frozen
file exactly (a frozen task missing on disk or an unfrozen task fails). A pin file with no tasks, an empty
or duplicate task id is refused; each task id must name its directory; links are refused on the path to
every file read. The frozen file must be held independently of the checkout; the raw-byte digest
identifies one checkout, not a run's provenance. `--diff-fixture <dir>` lists file differences from the current fixture as a diagnostic only.
Computing pins freezes nothing.
