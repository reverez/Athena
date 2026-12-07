# S02 paired verifier diagnostic comparison

Refs [#14](https://github.com/reverez/Athena/issues/14), [#47](https://github.com/reverez/Athena/pull/47), [#78](https://github.com/reverez/Athena/pull/78). Offline diagnostic scaffold, not another task runner or general RIEF scorer. It compares a public-check-only arm with a public-check plus reviewed-requirement-verifier arm using externally verified held-out verdicts on each exact final candidate.

## Study design to freeze independently

Use at least two distinct fresh held-out tasks as required by #14, plus the already established parcel-ledger regression controls separately. Freeze task/spec/workspace/hidden-checker/policy digests, the additional reviewed checker digest, equal time budgets, seed/order plan and all permitted tools before either arm. The hidden judge must be separate from the reviewed verifier. Counterbalance arm order and prevent solution/feedback transfer. Keep the independent hidden tests outside candidate-controlled paths; same-user Windows execution is not filesystem isolation. Do not weaken production verification for the baseline: it is a controlled disposable evaluation arm, never an authorized patch delivery to real source.

Trusted evaluation owner must map actual task/step receipts, independently verify candidate and checker bytes, include all wall-clock time (including task-specific verifier preparation, corrections and failures under the registered accounting rule), record order and audit candidate preservation and absence of private feedback. Hidden evaluation should happen for each available final candidate regardless of workflow gate; no candidate means not_run, not a fabricated failure or success. Record censoring and missing evidence. The schema and tests here are proposed synthetic inputs, not a replacement for existing receipts. No secrets, hidden checks or answers belong in public receipts.

## Definitions

- Verified delivery: workflow reports delivered and independent hidden judge passes the exact candidate. In the baseline this means a disposable proposed deliverable only.
- Incorrect delivery: delivered with independent hidden fail.
- False failure: reviewed verifier returns fail on a candidate independently judged passing. Denominator: hidden-passing candidates with a decisive reviewed pass/fail on those same bytes. Infrastructure errors and non-runs are separate nondecisions, not false failures.
- False pass: reviewed verifier passes a hidden-failing candidate; analogous denominator.
- Hidden pass and verified delivery are separate: a preserved correct candidate can fail a reviewed gate and remain needs_review.
- Incomplete/contaminated comparisons suppress aggregate comparative outputs while keeping observed elapsed, failure counts and paired outcomes. Error/non-run reviewed checks are explicitly counted and must be discussed; a low false-failure fraction with few decisive checks is not evidence of good verifier quality.

No confidence or generalization claims from two tasks. Report case-by-case outcomes, counts, overhead and reviewer uncertainty. Do not use these results to weaken acceptance or expose private feedback. The adapter does not verify actual receipt bytes, provenance, clocks, order, checker independence or custody; it checks declared pins/consistency only. The existing runtime and RIEF owner retain execution and acceptance authority. Before live use: accepted #13/#14 prerequisites as applicable, A09/Phase 0 and explicit attended owner authorization. Actual task receipt mapping and fresh held-out inputs remain for Claude/evaluation owner.

Run synthetic development controls:

```powershell
python -B -m unittest discover -s benchmarks/verifier_comparison -p "test_*.py" -v
```
