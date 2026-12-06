# E02 paired fresh-seed uncertainty foundation

Refs #24 and PR #59. The current ODE pilot reports exact RHS evaluation counts, per-metric spread and measured runtime, but explicitly has only three fresh-seed repeats and no confidence interval. This module consumes the **raw reproduction ledger record**, not aggregated report medians; it does not run the pilot, verify a ledger, authorize a promotion or modify the experiment engine.

## Analysis contract

- Pass the exact registered reproduction seed list from the pinned specification. The adapter matches #59's `kind: reproduction`, `baseline_repeats`, `repeats`, `passed`, and per-repeat `seed`, `status`, `gates_passed`, `metrics` fields.
- For a minimized metric the paired difference is baseline minus candidate; positive means improvement. Pair by seed, not row position. Keep the actual pairs and all missing/failed seeds in the output. Refuse aggregate efficacy estimates on incomplete or failed reproduction, even when the surviving pairs look promising.
- For deterministic quantities such as `rhs_evals`, report exact observed values and differences, not timing uncertainty. A zero or identical measured value does not prove generality.
- For time or memory, the observational unit is the independent seed-level pair, not the eight oscillator trajectories within the same evaluator or a repeated read of the same measurement. By default report descriptive paired differences only. Opting into a conditional interval requires preregistered iid seed-level sampling and a defensible measurement design with workload/environment matching, randomized or balanced run order, repeat and warm-up rules and no optional stopping.
- For sorted paired differences D_(1)..D_(n), the two-sided interval [D_(k), D_(n-k+1)] has conservative coverage at least 1 - 2 * sum_{j=0}^{k-1} C(n,j)/2^n under the iid median model. Choose the narrowest symmetric order-statistic interval meeting the declared confidence. If there is none, return no finite interval and the maximum possible finite coverage. This is an interval for the median difference, not a confidence interval for a speedup ratio or a mean. No parametric assumptions, normal approximation or bootstrap of three points.

At n=3 even the widest finite order-statistic interval has coverage 75%; n=6 gives 96.875% for the range. Six is only the mathematical minimum for a finite 95% interval, **not** a recommended sample size or evidence that a host benchmark is iid. Plan sample size using a useful effect and desired precision before observing results; distinguish separate run blocks from repeated trajectory measurements. Correlated runs, cache drift, search-selected results and measurements on one laptop can invalidate broader inference. No interval automatically establishes usefulness.

## Integration handoff

First reconcile #59/#69/#71 and verify the ledger, spec/tree/evaluator pins, final decision and independently verified receipt content with accepted engine APIs; use the same verified bytes throughout. The adapter does not authenticate a dictionary or check that a caller chose the real registered seeds. Confirm the reproduction record belongs to the final candidate and the declared experiment. Do not derive pairing from aggregated `report.json` or infer data for a failed arm. Add the structured output to the pilot report only after Lead review and keep objective cost separate from measured timing. A candidate rejected for correctness or non-reproduction stays rejected. Existing engine promotion rules are unchanged.

Run synthetic tests:

```powershell
python -B -m unittest discover -s benchmarks/experiment_uncertainty -p "test_*.py" -v
```

This does not authorize any pilot execution, model launch, new sampling or system change. The tests use fabricated rows, not observed ODE metrics.

## Exact ledger integration adapter

`ledger_adapter.review_ledger(raw_bytes, expected_sha256, expected_spec_hash, metric, deterministic=False)` accepts a bounded snapshot (16 MiB maximum), hashes and parses the same bytes, uses the existing E01 `ledger.verify_records` and `hashing.json_hash`, verifies a unique header/final/reproduction, registered seed list, retained candidate tree identity and final evaluator pin. It rejects incomplete or torn snapshots and a mismatch between final decision and reproduction result. No writer lock or repair operation is performed. The two expected hashes must come from separately trusted receipt custody, not from the untrusted candidate or a new hash of an unexplained file. A valid chain and digest do not independently authenticate evaluator output or prove that a candidate executed. The existing E01 reproduction executes baseline then candidate; the adapter deliberately exposes no iid opt-in and reports descriptive timing differences only. The existing mathematical interval helper is for a separately justified sampling design, not the default E01 ledger. This is not an acceptance decision, production CLI, or authorization to execute the pilot.

### Reproduction reservations and real-format regression

The adapter additionally checks every successful reproduction repeat against its unique E01 evaluation-start ordinal, label, seed and before/after candidate/evaluator pins; the final evaluation count must equal the contiguous reservation count. Failed repeats remain non-successes and do not require a successful receipt ordinal. A new hosted test runs the existing trusted toy-sum fixture in a temporary directory through the actual E01 loop with a fixed linear-sum proposal and bounded subprocess executor, then checks three paired fresh-seed deterministic cost differences (1830 minus 60 = 1770) against the generated ledger. The test's in-process outer hash is fixture evidence, not independently held production provenance. No production execution or inference is involved. Re-run on the integrated tree after #65/#71 and pilot integration.
