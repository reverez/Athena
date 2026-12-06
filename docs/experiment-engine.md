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
One writer holds the directory through evaluation and receipt generation. Preserve the ledger,
candidate change records and evaluation receipts together. Resume checks retained changes against
the ledger and verifies each reconstructed tree before evaluation. Each evaluation reserves a
budget slot in a durable ledger record before execution; an interruption does not refund that
slot. Evaluation receipt names include the reservation ordinal, so restarting a baseline or
fresh-seed phase never overwrites the earlier results. A full paired fresh-seed reproduction must
fit the remaining evaluation budget before it can begin.

The engine checks candidate file content before and after each repeat and aborts on detected
changes, including during baseline or reproduction. The original baseline pin must also still
match when the run finishes. Numeric gates distinguish numbers from booleans; integer and float
metrics remain compatible.

Engine 1.1.0 adds these accounting records and changes the decision digest and receipt naming.
Earlier ledgers remain readable through the CLI hash-chain verifier but cannot be resumed with
the new driver. Preserve those historical runs and start a new run directory.

## Committed head checkpoint

After each record is fsynced, the writer atomically replaces `ledger.head` with that record's
sequence number and hash. It does this under the writer lock: first a temporary file, then fsync,
then rename. On open, after any torn-tail repair, the ledger must still contain the
checkpointed record with the same hash. It may be at most one record ahead, which happens when the
writer died between the record and its checkpoint; the head is then advanced. Missing committed
records, a hash mismatch, a ledger further ahead, or a missing or malformed checkpoint for a non-empty
ledger all refuse to resume. A deleted suffix therefore never refunds evaluation reservations.
Preserve `ledger.head` with the ledger. Ledgers written before the checkpoint existed can still be
verified through the CLI, but cannot be resumed.

## Limits

The driver checks the wall deadline before proposing and between evaluations, and passes the
remaining time to each evaluator. A proposer runs synchronously in the trusted driver and
reports its request count on return. After a hard interruption, wall-time and proposer-request
accounting still resume from the last durable record; evaluation reservations are charged
conservatively even if no result was written. This does not enforce a live inference budget.

The default Windows Job Object bounds evaluation time, memory and process count. The evaluator
tree is hash-checked before and after execution. The command comes from the trusted spec. The
process uses the current user's filesystem permissions, with proxy settings as advisory network
controls. Use trusted, reviewed candidate code and evaluator commands. Model-generated
candidates and live optimization require filesystem isolation and broker-owned budgets.

The head checkpoint detects truncation or substitution of committed records. It does not stop a
process running as the same user from rewriting both the ledger and `ledger.head` consistently.
That needs an external trust boundary (#11).
