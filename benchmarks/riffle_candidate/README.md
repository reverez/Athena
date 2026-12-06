# R02 candidate implementation scaffold

Refs [#26](https://github.com/reverez/Athena/issues/26) and [#86](https://github.com/reverez/Athena/pull/86). This is a **candidate**, not an independent scientific evaluator, completed reproduction or authorization to execute the registered study.

The proposed target is the ideal Gilbert–Shannon–Reeds riffle-shuffle model described in Bayer and Diaconis (1992), *Trailing the Dovetail Shuffle to its Lair*, Theorem 1 and Table 1 ([publication record](https://www.jstor.org/stable/2959752)). The exact algorithm groups probabilities by Eulerian descent counts and uses integer arithmetic and reduced fractions. No external files or packages are needed. Inputs are bounded before computation. Mass and range invariants are checked. Complexity is O(n²) integer recurrence operations and O(n) row storage; bit complexity grows with integer size.

## Public development checks only

```powershell
python -B -m unittest discover -s benchmarks/riffle_candidate -p "test_*.py" -v
python -B benchmarks/riffle_candidate/riffle.py --cards 2 --riffles 1
```

The CLI emits one compact JSON object with schema, input integers and exact numerator/denominator decimal strings; it does not claim evaluator identity, pass status, environment or timing. Invalid arguments exit nonzero without a successful record. Hosted tests exercise small public controls only, not the proposed published 52-card target.

## Integration handoff

- Review and freeze the study design #86, source provenance and acceptable scope; accepted E01/E02/R01 contracts and scientific/owner decisions remain prerequisites.
- Independent evaluator owner implements the separate inclusion-exclusion oracle and bounded assignment enumeration, pins its bytes and private tests outside candidate control, and verifies the candidate subprocess output against the oracle and published rounding tolerance. Candidate internal mass checks and these unit tests are not independent acceptance. Do not copy the recurrence into the independent oracle.
- Use the existing experiment runner for the approved fixed study; the trusted wrapper records exact source/candidate/evaluator hashes, input parameters, actual elapsed time, environment, exit and receipt status. Parse bounded output, reject duplicate keys, wrong schema, wrong inputs, noncanonical/reducible fractions, wrong or missing result and extra fields. Do not trust candidate-supplied metadata. No duplicate runner or ledger is introduced.
- Bind the accepted result to R01 observation and literature records with distinct provenance. Record all failures, deviations and review limits. Published values are public, so the reproduction target is not blind; alternative private cases are still necessary.

This scaffold does not perform the scientific study, validate the paper itself, launch inference, or claim issue acceptance. No raw source PDF is redistributed.
