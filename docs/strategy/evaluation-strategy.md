# Evaluation strategy: practical productivity parity

Status: **proposed** (Deliverable H). This extends [RIEF](../evaluation.md) and its controlled-experiment protocol, which remain authoritative for method. The goal is **measurable productivity parity on defined workload families**, not "X % of Opus intelligence".

## Comparison design
- **Arms:** (H) Hermes-Lab local, the configuration under test; (C) Claude Code with Opus on the same task; optionally (H′) a Hermes-Lab variant (model, workflow, worker).
- **Equal initial conditions:** the same repository snapshot, task text, allowed tools, time limit and acceptance suite. The acceptance suite is held by the verifier and hidden from both agents (except designated public tests).
- **Original tasks only** (ADR-009). No AstraFlow and no public benchmark instances as acceptance, because of contamination. Public benchmarks are only a *methodology* source.
- **Intervention accounting:** count every human message, approval and fix, timestamped. An intervention that supplies a solution makes the run a failure for autonomy metrics.
- **Repeats:** ≥ 3 per task per arm where budget allows. Report the median and range, and never a cherry-picked best.
- **Frontier-arm cost:** C-arm runs consume the user's provider quota. Schedule small paired samples and record the quota state.

## Metrics
| Metric | Definition |
|---|---|
| Verified success rate | tasks passing the full hidden acceptance / tasks attempted |
| Time to verified completion | wall time from submission to accepted deliverable, including retries and model switches |
| Equal-time productivity | accepted tasks in a fixed window (e.g. 2 h) |
| Daily verified output | accepted tasks per day under *actual* availability: local is limited by heat, RAM and concurrency; C is limited by quota |
| Intervention burden | human actions per accepted task |
| Recovery | fraction of runs that recover from an injected failure (test failure, tool error, crash) |
| Scope discipline | changes outside allowed files; regressions |
| Resource cost (local) | GiB read/written, peak RAM, GPU temp, energy proxy (GPU W × time if available) |
| Long-horizon completion | success versus task length (METR-style time-horizon curve: human-estimated minutes per task) |

## Workload families (A–F) and first instruments
| Domain | Task source | Acceptance | Borrowed method |
|---|---|---|---|
| A Software creation | 3–5 original specs (CLI, API, simulation lib) built from blueprints | hidden functional tests, build, docs presence, spec checks | Commit0 (build a library from spec plus tests) |
| B Engineering | the existing held-out multi-file suite (parcel-ledger, shift-roster, sensor-refactor), extended with planted interacting bugs | hidden tests, regressions, scope | SWE-bench (issue → patch → hidden tests) |
| C Research reproduction | reproduce a small published computational result (e.g. an algorithm's reported complexity curve) | method-fidelity rubric + numeric tolerance + reproducibility | PaperBench (rubric-based reproduction) |
| D Simulation | build or modify a SimPy/NumPy model under constraints | analytic invariants, conservation checks, seeds | — |
| E Optimization | fixed-budget improvement of a metric (experiment contract) | best verified improvement, correctness preserved, cost per improvement | MLE-bench (competition-style metric under a budget) |
| F Productivity | document/extraction tasks with reference answers | exact or rubric match | — |

Benchmark methodology (SWE-bench, Commit0, PaperBench, MLE-bench, METR time horizons) is borrowed. Their published scores say nothing about local performance and must not be quoted as Hermes-Lab results.

## Reporting rule
A parity claim names the family, the task count, both arms' success rates with intervals, median times and the intervention burden, for example: "on 12 family-B tasks, H 9/12 (median 6.1 min), C 11/12 (median 2.3 min), interventions 0.3 vs 0.1". There is no aggregate "intelligence" score.

## Immediate next step
Run family B with the current suite in both arms (3 tasks × 3 repeats). It gives the first real baseline gap, is cheap, and reuses existing hidden checks (backlog WP-06).
