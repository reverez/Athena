# R02 research receipt bridge — offline proposal

Refs [#26](https://github.com/reverez/Athena/issues/26), [#90](https://github.com/reverez/Athena/pull/90), [#91](https://github.com/reverez/Athena/pull/91). This standalone read-only adapter is not a new ledger or accepted schema. The current E01 Evaluator returns an evaluation record with seed, ordinal, return code, timeout, before/after evaluator hashes, status and metrics. It permits string/boolean metrics. The current R01 v1 observation accepts only a finite numeric value and an integer seed. The proposed R02 exact rational value and deterministic sampling therefore cannot be truthfully projected into R01 v1 without a schema decision.

The proposed evaluator result metrics are cards/riffles as integers, numerator/denominator as canonical reduced decimal strings, and exact_match as boolean. The evaluator owner writes these only after actually verifying the candidate using the approved independent oracle. The bridge checks original result-file bytes against an externally pinned digest, canonical E01 evaluation record against a separately pinned digest, and matches metric, status, input and evaluator declarations. It outputs an exact-value review descriptor, not an R01 v1 observation or accepted result. E01's administrative seed is retained separately from scientific seed (null for this deterministic target). No float conversion or invented seed.

## Trust boundary

Trusted integrator must first verify accepted E01 ledger integrity and committed head, extract the correct evaluation from its candidate/reproduction context, verify actual candidate tree and evaluator bytes, and retain the result file hash independently at execution. Current main evaluator does not emit a result-file hash in its returned record; the accepted integration needs to capture that hash in trusted evidence. Computing a pin from mutable files at review time is not sufficient. Candidate tree and ledger head are carried as externally verified declarations, not checked by this adapter. The bridge does not authenticate caller, enforce isolation, run the oracle or assert source validity. Do not take registration or pins from a candidate. Capture must be bounded upstream. No real run or source claim is accepted by this module.

## Next implementation steps

1. Lead agrees with E01 owner on trusted result-file hashing and ledger extraction, with accepted #65/#71 integrity behavior. Review exact engine version; do not change shared runtime on this branch.
2. Evaluator owner reviews and takes custody of #91 and supplies the approved E01 result writer and independent tests.
3. R01 owner reviews a versioned schema extension/migration (exact rational type, deterministic/stochastic sampling, explicit provenance), preserving v1 read compatibility and never weakening unresolved review obligations. Until then keep this descriptor as a proposed review artifact, not a v1 record.
4. Execute only after accepted dependencies, study registration and owner approval. Record deviations/negative findings and independent scientific verdict separately.

Run public synthetic tests from repository root:

```powershell
python -B -m unittest discover -s benchmarks/research_receipt_bridge -p "test_*.py" -v
```

No dependencies, laptop work, inference or actual published-target execution.
