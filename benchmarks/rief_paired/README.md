# Paired RIEF benchmark foundation (I06 / #22)

Status: offline accounting prototype, not a real Athena/Opus benchmark or I06 acceptance. See [evaluation methodology](../../docs/evaluation.md) and [issue #22](https://github.com/reverez/Athena/issues/22).

## Objective and design

Compare independently accepted engineering tasks per total task wall-clock hour. A pair binds both arms to the same original task, seed, starting workspace, specification, evaluator, time cap and attempt cap. The arm profiles pin model, harness, tools and permission configuration (with differences documented by the study operator). Freeze the manifest before execution; its canonical SHA-256 digest is required in every receipt. Use fresh workspaces and no cross-arm solution reuse. Keep the hidden evaluator outside the candidate's authority. Do not reuse AstraFlow.

Predeclare sample size, repetitions, strata and arm order. Suggested strata are multi-file repair, feature/build, repository analysis, document reasoning and recovery. The two arms need not be simultaneous; actual order and equivalence must be independently checked against external evidence. The planned arm order is stored, but not proven by this prototype. Athena remains local-only: Opus is a separate comparator, never fallback inference.

## Contract

Manifest: schema, study ID, two profile digests, ordered pairs. Each pair has a unique ID, stratum, task ID, seed, three content pins (workspace/spec/evaluator), time and attempt caps, and planned arm order. Digest uses ASCII JSON, sorted object keys, compact separators, no NaN; the ordered pairs are part of the hash.

One cumulative receipt per pair/arm, including all attempts and recovery. Pin the manifest, workspace, spec, evaluator, arm profile, execution receipt and, when evaluated, candidate/evaluator receipt hashes. Elapsed milliseconds must be positive and include task-attributable startup, all retries, tools, verification, switching and cleanup/recovery; shared setup can be disclosed separately, never subtracted from task-attributable time. Record actual elapsed even when it exceeds the cap. Intervention count is a nonnegative integer. See test fixtures for complete fields.

Outcomes: completed, failed, timeout, aborted, quota. Verdict: pass, fail, not_run. Accepted means completed **and** independently passed **and** within predeclared elapsed/attempt caps. A passed candidate does not equal a completed task. A cap breach remains in the denominator and counts as nonaccepted. An unstarted quota-limited arm remains missing; a quota-interrupted started arm gets its actual receipt and quota outcome. Do not invent zero-time receipts or delete failures.

## Output and interpretation

- Whole-study and stratum totals: planned/recorded/accepted tasks, candidate passes, actual wall time, interventions, outcomes, budget breaches, median elapsed time.
- Only with a complete, non-quota-censored receipt set: accepted tasks per wall-clock hour, paired acceptance (Athena-only, Opus-only, same), median paired elapsed-time difference (Athena minus Opus).
- Missing or quota-censored studies return descriptive counts only; all comparative rates and paired differences are null. No ratio is fabricated from zero accepted tasks.
- Every result requires independent review. This module checks consistency and pin equality, not authenticity of receipt bytes, evaluator independence, actual execution order or tool settings. It does not execute candidates, verify receipt signatures, estimate confidence intervals or infer general intelligence. Report per-workload sample sizes and confounds; uncertainty estimation, if appropriate, resamples by task, not individual checks.

## Run (Python 3.12, no dependencies)

From repository root:

```powershell
python -B -m unittest discover -s benchmarks/rief_paired -p "test_*.py" -v
python -B benchmarks/rief_paired/paired.py <manifest.json> <receipts.json>
```

The synthetic test fixture contains an executable example with two pairs and deliberately different outcomes. To export those invented inputs into temporary files, run from the prototype directory:

```powershell
python -B -c "import json, tempfile, pathlib; from test_paired import fixture; m,r=fixture(); p=pathlib.Path(tempfile.mkdtemp()); (p/'manifest.json').write_text(json.dumps(m), encoding='utf-8'); (p/'receipts.json').write_text(json.dumps(r), encoding='utf-8'); print(p)"
```

Exit 0: complete declared receipt set, review still required. Exit 1: malformed/inconsistent input. Exit 2: incomplete or quota-censored. Synthetic throughput values are accounting examples, not measured model results.

## Remaining gates

Coordinate real held-out task manifest with #14/#16 and evaluation owner; independently freeze workspace/spec/evaluator hashes and profiles. Add trusted receipt adapters and independent evidence verification before claiming measured RIEF results. Agree on treatment of setup, operational aborts and actual execution order. Phase 0 and owner approval are required for live local runs; comparator quota/authorization is separate. No live execution or model downloads are authorized by this PR.
## Receipt-byte binding extension

Use `evidence.review_report(manifest, receipts, blob_by_digest)` in the future trusted evaluation adapter. It hashes the original supplied UTF-8 JSON bytes before parsing (not a reserialization), rejects duplicate fields, and checks execution/evaluator envelopes against the cumulative row, candidate and frozen protocol pins. Supply a digest-keyed map of exact bytes from trusted storage. The proposed versioned envelope formats are in `evidence.py` and public synthetic examples in `test_evidence.py`; existing runtime receipts are not claimed to implement these schemas. Preserve raw runtime/evaluator receipts separately and have the adapter independently bind them to the envelope before real use.

The execution envelope declares UTC start/end milliseconds, elapsed milliseconds, attempts, interventions, outcome and candidate. The evaluation envelope binds the same study/run/profile pins, candidate, execution digest, verdict and reviewer ID. Missing/mismatched bytes or reversed/overlapping within-pair intervals block comparison; complete byte-bound quota studies still suppress comparisons through existing accounting. The proposed 1-second UTC/elapsed discrepancy tolerance requires reviewer approval; it is not a measurement of actual clock accuracy. The original summary remains useful for descriptive declared accounting but does not perform byte verification.

No actual comparator, real receipt adapter, trusted clock, reviewer authentication, global lease verification or independent evaluator execution is provided. Eight additional public synthetic tests cover the envelope binding and negative controls. The next step is to map actual runner/verifier receipts and establish independent custody before any approved study.
