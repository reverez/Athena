# Offline experiment engine

The experiment engine evaluates deterministic, reviewed fixtures against a pinned baseline and evaluator. It records the run in a hash-chained ledger and uses separate seeds to reproduce a candidate's results. A promotion decision is a review result. It applies no changes to Athena.

## Verify a fixture or run

```powershell
python -B -m hermeslab.experiments validate benchmarks/experiments/toy-sum/spec.json
python -B scripts/Test-ExperimentEngine.py
python -B -m hermeslab.experiments verify <run-directory>
```

The engine's Python entry point is `hermeslab.experiments.loop.run`. It takes a resolved spec, a run directory, and a trusted deterministic proposer. Resume with the same spec and run directory. One writer holds the directory through evaluation and receipt generation. Preserve the ledger and candidate change records together. Resume checks the retained changes used to rebuild the best candidate against the ledger and verifies each reconstructed tree before evaluation. The CLI verifies the ledger records and hash chain. It does not reconstruct candidate trees.

## Limits

The wall budget caps the time passed to each evaluator based on the remaining budget. The driver checks the deadline between evaluations and before invoking a proposer. A proposer runs synchronously in the trusted driver. Its request count is reported by the proposer and checked after it returns. The engine has no inference broker. After a hard interruption, accounting resumes from the last durable record.

The default Windows Job Object bounds evaluation time, memory, and process count. The evaluator tree is hash-checked before and after execution. The command comes from the trusted spec, and the process runs with the current user's filesystem permissions. Proxy settings do not enforce network isolation. Use trusted reviewed candidate code and evaluator commands only. Model-generated candidates and live optimization require separate isolation and resource controls.
