# E01 → R01 ledger-bound observation foundation

Refs #25, #23, #66, #71, #90. A deliberately narrow, read-only prototype against E01 1.1.0's existing ledger record structure. Imports the canonical experiment hashing and chain checker rather than implementing a second ledger. No runner calls, repairs, local machine operations, retrieval or inference.

## Trust boundary

A separately controlled reviewer supplies an exact complete ledger-byte digest, record count, final record hash, expected experiment and external run IDs, spec and evaluator pins, captured after the writer has finished. Obtain these from an approved custody mechanism, not by reading an untrusted adjacent ledger.head and calling it an independent pin. The adapter receives immutable bytes and never opens paths supplied by ledger data. It rejects a mismatched, incomplete, malformed or altered snapshot; verifies the chain and exact header/spec/final pins; binds the selected successful baseline repeat to its preceding budget reservation, candidate/evaluator hashes, exit and gate status. It emits a v1-shaped seeded numeric observation plus distinct binding metadata and unresolved review obligations. The observation receipt_sha256 refers to the ledger result record, not a raw evaluator artifact. Unit labels are trusted caller policy, not verified by the ledger.

This checks ledger binding only. A correctly rehashed forged ledger and forged external anchor can still pass; neither same-user data nor declarations establish evaluator independence. E01 #65/#71 integrated integrity checks, independent external custody, raw output/executor verification, study-specific gates and a trusted review decision remain mandatory. The adapter is not an authorization, acceptance or promotion system. Do not clear #90 validator's external receipt obligation merely from this result. No deterministic/no-seed or exact-rational schema extension here: the current E01 seeded baseline is a separate case from R02 #86. Candidate and reproduction repeats, all failed metrics, abandoned reservations, spec semantics, full run budget/recovery verification and raw receipt verification are future separate work.

## Test command

    python -B -m unittest discover -s benchmarks/research_receipt_foundation -p "test_*.py" -v

Eight tests construct synthetic E01 record snapshots with canonical record hashing, then exercise binding and negative controls. No actual study run. Fixtures intentionally exercise byte/record/pin linkage, not full E01 spec validation. An integration owner should add real accepted E01 fixture receipts, verify #71 head and accepted ledger version, and map output to #90's review packet without dropping any independent obligations before exposing a production adapter.

## Actual engine contract test

An additional integration test runs the existing trusted toy-sum fixture through the actual E01 loop in a temporary directory, using one fixed non-model proposal and a bounded subprocess executor. It binds all three baseline observations to the emitted ledger, compares the raw result metrics to the recorded repeats, refuses a candidate ordinal and an absent metric, and verifies the ledger bytes remain unchanged. This is an offline software contract test, not a scientific study, live inference, a sandbox qualification, or an independent custody test. The fixture anchor is constructed in-process solely for testing. The subprocess executor does not enforce memory/process containment. Re-run on the combined tree after #65/#71 integration; passing this test does not prove the committed-head mechanism is integrated or that real receipts are externally authenticated.
