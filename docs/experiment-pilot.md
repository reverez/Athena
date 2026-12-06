# Experiment pilot: ODE integrator cost (#24, offline)

The first end-to-end use of the [offline experiment engine](experiment-engine.md) on a bounded computational
optimisation problem. It runs on engine 1.1.0 as integrated in PR #55, with no engine changes. The proposer is a
conventional numerical search. No model, no inference and no lease are involved.

> **Result class:** offline fixture. This is a synthetic benchmark problem with a deterministic cost. It shows the
> workflow works. It is not a finding about Athena's capability, and its timings come from one machine.

## Problem

Integrate 8 damped harmonic oscillators per seed to t = 10. The frequency, damping ratio and initial state are
drawn from the seed. Compare the result with the closed-form solution, which the evaluator computes itself,
independently of the candidate.

| Element | Definition |
|---|---|
| Baseline | `baseline/config.json`: midpoint, 8000 steps (128,000 RHS calls per evaluation); pinned by tree hash |
| Allowed modification | `config.json` only (integrator: euler, midpoint or rk4; step count). `sim.py` is prohibited |
| Correctness gates | `finite == true`; `max_rel_error <= 1e-5` on every repeat |
| Objective | minimise `rhs_evals`, counted by the evaluator (deterministic) |
| Measured, reported only | `sim_ms` (integration wall time), `peak_wset_mib`, evaluator seconds |
| Seeds | search 1, 2, 3; fresh reproduction 101, 102, 103 |
| Budgets | 24 iterations, 90 evaluations, 900 s wall time, 0 inference requests; 30 s, 512 MiB and 4 processes per evaluation |
| Acceptance | median improves on the current best by at least 2 %, with all gates passing on all repeats |
| Retention | kept candidate trees, plus every change record and evaluation receipt |
| Negative control | `spec-negative.json`: the baseline is already RK4 at 185 steps, so the expected decision is no-improvement |

The proposer (`benchmarks/experiments/ode-pilot/optimizer.py`) works through the integrators in turn:
1. Geometric descent: halve the step count while the result stays feasible.
2. If the first probe fails, a single probe at the largest step count that could still beat the best.
3. Geometric bisection down to a 5 % ratio.

It learns only whether each of its own proposals was feasible, from the engine's history summary. It never sees the
evaluator, the gate values or the seeds. Because it replays its search from that history, a resumed run proposes
the same candidates as an uninterrupted one. Optuna and SciPy are not used: a monotone one-dimensional search over
three discrete methods needs neither. They remain candidates for multi-parameter spaces (WP-11, Strata flags).

## Run

```powershell
python -B scripts/Invoke-ExperimentPilot.py --run-dir $env:TEMP\athena-pilot
python -B scripts/Invoke-ExperimentPilot.py --negative --run-dir $env:TEMP\athena-pilot-negative
python -B scripts/Test-ExperimentPilot.py
```

The runner writes the ledger, receipts, `report.json` and `report.md` inside `--run-dir` only. Run it again on
the same directory to resume. A `promote` decision is a recommendation recorded in that ledger: nothing is
applied to any source tree or to the operational runtime.

## Offline results (2026-12-06, native Windows, Python 3.14, evaluator in the sandbox job object)

| Spec | Candidates | Evaluations | Wall time | Decision |
|---|---|---|---|---|
| `spec.json` | 13 (7 kept, 6 discarded) | 48 of 90 | 11.6 s | **promote** RK4 at 185 steps: 5,920 RHS evaluations instead of 128,000 (95.4 % fewer RHS evaluations on this fixture) |
| `spec-negative.json` | 6 (all discarded on the error gate) | 21 of 90 | 4.9 s | **no-improvement**: the baseline stands |

- **Search seeds:** the selected configuration sits on the gate boundary, with a worst error of 9.93e-6 against
  the 1e-5 limit. The next probe down, 177 steps, failed at 1.19e-5.
- **Fresh seeds:** its worst error was 3.04e-6, so the reproduction gate passed. The margin depends on the seeds,
  and the fresh seeds happened to be easier. A stricter design would add an a priori safety margin.
- **Scope of the 95.4 %:** it counts right-hand-side evaluations of this synthetic fixture. It is not Athena
  inference acceleration, says nothing about LLM performance, and is not a proven wall-clock improvement.
- **185 steps:** the cheapest configuration the monotone search found, to a 5 % step ratio, on the search seeds.
  It is not a proven global optimum.
- **Measured integration time:** the median fell from 17 ms to 1.0 ms (×16.6). That is 3 repeats on one machine,
  with no confidence interval, so a wall-clock improvement is not established.
- **Error spread:** reported per candidate (min/median/max over 3 seeds × 8 trajectories). `rhs_evals` is exact.
- **Integrity:** the evaluator hash was unchanged, the ledger chain verified, and the deterministic decision digest
  was identical across in-process, sandboxed and resumed runs.

## Readiness

| Pilot requirement | Status | Evidence |
|---|---|---|
| Reproducible baseline | met offline | pinned tree hash; baseline evaluated first on all search seeds |
| Explicit allowed modifications | met | `permitted_paths: [config.json]`, `sim.py` prohibited, scope checked before evaluation |
| Independent correctness checks | met | closed-form reference in the pinned evaluator; gates applied to every repeat |
| Quantitative objective | met | evaluator-counted `rhs_evals` |
| Fixed evaluation budgets | met | iterations, evaluations, wall time and inference; each evaluation is reserved in the ledger |
| Candidate retention and rejection | met | 7 kept, 6 discarded with gate reasons; kept trees and every change record retained |
| Reproducibility checks | met | fresh-seed reproduction gate; identical deterministic digest across independent and resumed runs |
| Negative-result reporting | met | negative control reports no-improvement in `report.json` and `report.md` |
| Track cost, runtime, resources and uncertainty (#24) | partly met | cost exact; runtime, memory and error spread reported; no confidence intervals or repeated-run statistics yet. `gates_passed_all` in the report is true only when every scheduled repeat ran, succeeded and passed |

Tests: `scripts/Test-ExperimentPilot.py` checks the optimiser against an oracle, positive and negative runs,
proposer isolation, reproducibility, resume, writes outside the run directory, and a run through the sandbox.

## Findings for the engine owner (no engine change made)

1. The engine's `decision_digest` includes measured metrics, so it differs between otherwise identical runs whose
   evaluator reports timings. The pilot computes a deterministic digest that leaves those metrics out. Proposal: a
   spec field naming measured metrics, which the engine digest would exclude.
2. The history summary tells a proposer whether a candidate failed a gate only through the free-text `reason`
   (`gates failed: …`, `improvement … below threshold`). Proposal: a structured `gates_passed` field in the
   history, so proposers do not have to parse the text.

## Dependencies and the smallest live validation

This pilot needs no inference, so its "live" step is a run on the canonical checkout's real environment, not a
model run. Before any LLM proposer or optimisation of the runtime itself:

- **Integration:** #55/#58 and ledger checkpoint #114 are integrated. The pilot candidate adds its CI step and distinguishes `checkpoint-verified`, `chain-only` and `failed` ledger evidence. Historical pilot evidence above predates the checkpoint; it is chain verification only. A failed ledger refuses report construction; chain-only is not a successful current pilot CLI outcome. Integration still requires exact-head CI and independent delta review.
- **Smallest live validation:** one attended run of `Invoke-ExperimentPilot.py` from the canonical checkout on `main`,
  with no session, daemon or engine running and no lease held (the pilot takes none). Record `report.json` as a
  receipt under `experiments/`. It is CPU-only, takes about 15 s, and is bounded by the job object.
- **Next target, gated:** WP-05 target 1 (a pure-Python hot path in Hermes-Lab) with the same workflow. Any
  model-generated candidate needs Phase 0 (P0-1 / #4 is still open), the broker (#17) owning request budgets,
  filesystem isolation for evaluators (#11, OPP-20/21) and explicit owner approval with one attended lease.
- Not in scope until the pilot shows value: AIDE or OpenEvolve search (#27) and self-optimisation (#28).
