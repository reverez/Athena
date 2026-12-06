# R02 evaluator-side scaffold

Refs [#26](https://github.com/reverez/Athena/issues/26), [#86](https://github.com/reverez/Athena/pull/86), [#87](https://github.com/reverez/Athena/pull/87). Separate implementation scope and mathematical method, but the candidate and this scaffold were authored by ChatGPT. **Not independently owned, frozen or accepted evidence.** The evaluation owner must review/reimplement if necessary, take custody, add private controls, pin the actual bytes and verify process and receipt provenance before use.

The oracle uses inclusion-exclusion Eulerian counts and positive excess above uniform rather than the candidate recurrence and half absolute sum. Both share the published probability formula, so a shared mathematical assumption can still be wrong. The bounded inverse-shuffle assignment enumeration uses neither formula and verifies small cases exactly; the public tests cross-check every n=1..6, m=0..2 combination. Inverse permutations have the same total variation to uniform.

Run public controls only:

```powershell
python -B -m unittest discover -s benchmarks/riffle_oracle -p "test_*.py" -v
```

No candidate import, subprocess launch, published 52-card target run, external download, runtime integration or inference. The exact reference comparison uses rational arithmetic and marks rounding ties unresolved. Passing a rounded comparison alone never establishes correctness.

## Integration boundary for the evaluator owner

- Keep accepted oracle and held-out inputs outside candidate-controlled paths; an ordinary Windows worktree is not a security boundary. Do not expose the expected result or private checks to the candidate. Review actual containment limits before running generated code.
- The existing trusted E01 execution/evaluation wrapper owns subprocess timeout, cumulative budget, bounded stdout/stderr capture, exit status, actual candidate and evaluator file hashes, source identity and receipt writing. Reject nonzero exit, timeout, unbounded output or missing pins. This module accepts bounded bytes and an exit code supplied by that wrapper; it does not authenticate them or prevent excessive upstream buffering. No new runner/ledger here.
- Supply the trusted registered input integers, not candidate-declared inputs. Strictly parse the candidate's one JSON object, reject unknown fields/duplicate keys, noncanonical fractions and wrong inputs, compare to exact oracle. Keep detailed oracle answers private.
- Review #86, freeze source and published reference tolerance separately; link independently reviewed exact verdict and rounded comparison to R01 observation/interpretation. Distinguish public development controls, private evaluation, actual registered execution and scientific acceptance. Do not merge or execute the study before accepted dependencies and approvals.
- For any future integration change, preserve distinct candidate and evaluator ownership. Do not infer scientific independence from different filenames or algorithms.

No issue closure or scientific conclusion is implied.
