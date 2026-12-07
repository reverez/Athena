# Offline WP-04 receipt review (#18)

Consumes the actual JSON shape written by [Measure-Qwen36Prefill.py](../../scripts/Measure-Qwen36Prefill.py), without importing the runner or launching anything. Review only the default A/B/A design: large, small, large host-budget arms with two fixed prompts per arm. It checks exact original receipt bytes against an externally supplied SHA-256; plan/arm identity, model and runtime pins, declared request method and prompt hashes, actual prompt-token count matching, admission, completion and cleanup. All incomplete or inconsistent studies return no comparative metrics.

The trusted caller freezes the model path, engine, context, model digest, Git commit, complete runtime file digest mapping, two prompt digests and exact A/B budgets before reviewing. See synthetic test data for the input shape. This runner decides large budget after admission, so an operator must register the resolved A/B plan independently before first request; a copied receipt is not a preregistration. Prompt hashes in the existing runner identify messages/tools, not full serialized chat inputs or every request option. The review checks recorded method separately; it cannot prove actual server flags or tokenizer serialization. Runtime Git status excludes untracked files; this is not a full environment integrity check.

Report per prompt: A1, B, A2, mean of A repeats, B-minus-A mean, A2-minus-A1 drift, and percentage difference where defined for prompt time, wall time and system-wide read GiB. Do not treat A/B/A as independent randomized samples; two prompts are not evidence of population-level benefit. System reads are machine-wide, not attribution to engine alone. No model quality, throughput promotion or #18 acceptance is inferred. No actual receipt, live benchmark, model download or native integration is performed here.

Run from repository root:

```powershell
python -B -m unittest discover -s benchmarks/prefill_receipt_review -p "test_*.py" -v
```

The public controls use invented receipt values. Real external pin custody, telemetry review, actual runtime configuration evidence and independent acceptance remain required.
