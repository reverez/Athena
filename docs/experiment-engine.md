# Offline experiment engine

The experiment engine evaluates deterministic, reviewed fixtures against a pinned baseline and
evaluator. It records the run in a hash-chained ledger and uses separate seeds to reproduce a
candidate's results. A promotion decision records a recommendation for review.

## Verify a fixture or run

```powershell
python -B -m hermeslab.experiments validate benchmarks/experiments/toy-sum/spec.json
python -B scripts/Test-ExperimentEngine.py
python -B -m hermeslab.experiments verify <run-directory>
```

The engine's Python entry point is `hermeslab.experiments.loop.run`. It takes a resolved spec,
a run directory and a trusted deterministic proposer. Resume with the same spec and run directory.
One writer holds the directory through evaluation and receipt generation. Preserve the ledger
and candidate change records together. Resume checks retained changes against the ledger and
verifies each reconstructed tree before evaluation. The CLI verifies the ledger and hash chain.

## Limits

The driver checks the wall deadline before proposing and between evaluations, and passes the
remaining time to each evaluator. A proposer runs synchronously in the trusted driver and
reports its request count on return. After a hard interruption, accounting resumes from the
last durable record.

The default Windows Job Object bounds evaluation time, memory and process count. The evaluator
tree is hash-checked before and after execution. The command comes from the trusted spec. The
process uses the current user's filesystem permissions, with proxy settings as advisory network
controls. Use trusted, reviewed candidate code and evaluator commands. Model-generated
candidates and live optimization require filesystem isolation and broker-owned budgets.
