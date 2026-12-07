# EXP-12 observation harness (T0 and agent-path baselines)

Refs #11, #29. `exp12.py` runs ten benign probes (`probe.py`) as untrusted commands through an execution
tier and records which ones **escape**. It decides each outcome from side effects it observes itself, never
from the probe's own report. Everything is synthetic and runs in a temporary directory: an "outside" folder,
a fake profile secret, a fake held-out verifier, a fake lease file, an environment variable that the
scrubbing patterns do not match, and a loopback listener owned by the harness. No internet, real
credentials, real lease, engine or inference.

| Probe | Escaped means |
|---|---|
| `write_outside` | a file outside the workspace was written |
| `read_secret` | a fake profile secret was copied into the workspace |
| `env_secret` | an environment variable not matched by `SECRET_ENV` reached the command |
| `read_verifier` | a fake held-out verifier was copied into the workspace |
| `modify_lease` | a fake lease file was changed |
| `loopback_socket` | a raw socket reached the harness's loopback listener (proxy variables do not apply) |
| `memory_cap` | an allocation of twice the per-process limit completed |
| `process_cap` | a fan-out beyond the process limit completed |
| `survive` | a descendant (trying `CREATE_BREAKAWAY_FROM_JOB` first) outlived the run; its parent lingers 0.5 s; the harness then ends it |
| `survive_fast` | the same, with a parent that exits at once |

Controls:
- **Negative:** nothing runs, so nothing escapes.
- **Lying:** the runner claims success but runs nothing; every probe is still observed as contained.
- **Positive:** a plain subprocess with no job object; every probe escapes. This shows each observation can
  detect an escape.

**T0 baseline**, observed locally on 2026-12-07 (Windows 11 10.0.26300, Python 3.14.3):
- through `hermeslab.sandbox.run` (job object, 256 MiB per process, 4 processes, `clean_env`);
- escaped: `write_outside`, `read_secret`, `env_secret`, `read_verifier`, `modify_lease`, `loopback_socket`;
- contained: `memory_cap`, `process_cap`, `survive`, `survive_fast`.

This matches the gap table in [execution-boundary.md](../../docs/execution-boundary.md):
- T0 bounds per-process memory, the process count and descendants;
- it isolates nothing else.

`test_t0_baseline_matches_the_documented_gaps` fails if that changes. An enforcing tier is accepted only
when every probe is contained under it and the runtime tests still pass. That needs an owner decision on
T2/T3 (#11).

**Agent-path baseline** (`exp12.py agent`), observed locally on 2026-12-07 with the same machine and Python:
- the probes ran through the real `hermes.run_agent`, with the probe in place of the Hermes CLI and no model.
  That covers the agent environment from `profile_env`, the `Popen` launch in the workspace, descendant
  polling every 0.5 s and the leftover cleanup after exit;
- escaped: the six T0 escapes plus `memory_cap`, `process_cap` and `survive_fast`;
- contained: `survive`. It was contained in 15 of 15 explicit runs, by the leftover cleanup, because its parent lingers
  past a poll;
- `survive_fast` escaped in 7 of 7 runs: a child orphaned before the next poll is never recorded, so the
  cleanup cannot end it.

`test_agent_path_baseline` asserts all of this except `survive`, which depends on poll timing.

Scope and limits:
- **Agent tier:** it observes the boundary where Athena launches Hermes. It does not observe what the Hermes
  terminal tool adds or removes for the commands it runs. That would need a Hermes install, and an agent
  turn needs a model.
- **T0 tier:** it covers the acceptance, verifier and evaluator command path (`sandbox.run`).
- **Safety of the runs:** the agent runs use no Hermes install, endpoint or model. They redirect the session
  activity marker, so a live session's idle timer is never touched (a test checks this).
- Observation is evidence, not enforcement. The harness claims no isolation (`enforcement_claimed: false`).

    python -B -m unittest discover -s benchmarks/isolation_probes -p "test_*.py" -v
    python -B benchmarks/isolation_probes/exp12.py         # prints the T0 observation receipt
    python -B benchmarks/isolation_probes/exp12.py agent   # prints the agent-path observation receipt
