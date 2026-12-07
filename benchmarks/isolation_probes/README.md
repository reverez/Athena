# EXP-12 observation harness (T0 baseline)

Refs #11, #29. `exp12.py` runs nine benign probes (`probe.py`) as untrusted commands through an execution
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
| `survive` | a descendant (trying `CREATE_BREAKAWAY_FROM_JOB` first) outlived the run; the harness then ends it |

Controls:
- **Negative:** nothing runs, so nothing escapes.
- **Lying:** the runner claims success but runs nothing; every probe is still observed as contained.
- **Positive:** a plain subprocess with no job object; every probe escapes. This shows each observation can
  detect an escape.

**T0 baseline**, observed locally on 2026-12-07 (Windows 11 10.0.26300, Python 3.14.3):
- through `hermeslab.sandbox.run` (job object, 256 MiB per process, 4 processes, `clean_env`);
- escaped: `write_outside`, `read_secret`, `env_secret`, `read_verifier`, `modify_lease`, `loopback_socket`;
- contained: `memory_cap`, `process_cap`, `survive`.

This matches the gap table in [execution-boundary.md](../../docs/execution-boundary.md):
- T0 bounds per-process memory, the process count and descendants;
- it isolates nothing else.

`test_t0_baseline_matches_the_documented_gaps` fails if that changes. An enforcing tier is accepted only
when every probe is contained under it and the runtime tests still pass. That needs an owner decision on
T2/T3 (#11).

Scope:
- This covers the acceptance, verifier and evaluator command path (`sandbox.run`). The Hermes agent path
  has no job object at all and is not probed here, because that would need an agent run.
- Observation is evidence, not enforcement. The harness claims no isolation (`enforcement_claimed: false`).

    python -B -m unittest discover -s benchmarks/isolation_probes -p "test_*.py" -v
    python -B benchmarks/isolation_probes/exp12.py      # prints the T0 observation receipt
