# Software factory pilot tasks (held out)

Original application specifications for end-to-end software factory pilots (#16). They were written for
Athena and are not derived from public benchmarks. Unlike `benchmarks/multifile`, a pilot starts from an
almost empty project. The agent must produce the specification, plan, task list, code, tests,
documentation and a runnable build.

| Pilot | Product | Hidden checks | Reference mutants |
|---|---|---|---|
| `stockroom` v1 | workshop inventory CLI: exact decimal quantities, locations, movement log, reorder report, all-or-nothing CSV import, zipapp build | 29 | 9 |

Layout per pilot:

| Path | Role | Copied into the agent's project? |
|---|---|---|
| `REQUIREMENTS.md` | the only input the agent sees | yes |
| `acceptance/checks.py` | independent black-box checker, run as the reviewed verifier (`--verification-script`). Prints `N/M checks passed` | **never** |
| `reference/` | my solution, used only to validate the checker | **never** |
| `reference-mutants.json` | plausible defects applied to the reference. Each must fail at least one hidden check | **never** |
| `pilot.json` | start blueprint, public files, budget and lifecycle stages | no |

Validate without a model (the reference must pass, every mutant must fail, and the run goes through the
runtime's reviewed-verifier gate):

    python -B benchmarks/factory-pilot/validate.py stockroom --runtime [--out <receipt.json>]

These checks are held out of the agent's workspace and prompts, not confidential. The same user account,
and so the agent's terminal, can read this folder (#11). Do not present a pilot as a blind benchmark.
Record validation receipts with `--out receipts/<name>.json`.

Never tune the checker on a pilot's own results. A changed specification gets a new version. The pilot
protocol, gap analysis and scorecard are in [docs/software-factory/pilot.md](../../docs/software-factory/pilot.md).
