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
The head is checked against the parsed records before any torn-tail repair. A refusal leaves the
ledger bytes, the torn tail and any `ledger.head.tmp` exactly as found. A resume records any repair it
made in its `resume` record (`torn_tail`, `completed_tail`, `head_advanced`).

Preserve `ledger.head` with the ledger. `python -B -m hermeslab.experiments verify` reports
`"integrity"`, which takes one of three values:
- `checkpoint-verified`: the chain is intact and matches the head.
- `chain-only`: the chain is intact but there is no `ledger.head`. This is what ledgers written before
  the checkpoint existed report. It is weaker, because a prefix whose suffix was removed looks the same.
- `failed`.

A `chain-only` ledger can still be read, but it cannot be resumed.

**Interruption, not power loss.** The guarantee covers a process that is killed or crashes, at any
point, with the files left by the operating system intact. The record and the temporary checkpoint
are fsynced, but `os.replace` alone does not make the rename's metadata durable on Windows. After a
power loss the checkpoint may point to an earlier record or be missing. The engine then refuses or
advances by one record as described above; it never refunds budget. This is not a power-loss
durability qualification.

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
