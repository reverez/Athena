# ODE integrator cost pilot (#24)

Offline experiment-engine pilot. See [docs/experiment-pilot.md](../../../docs/experiment-pilot.md).

- `baseline/`: pinned system under test (`sim.py`, prohibited) and `config.json` (the only permitted file).
- `baseline-rk4/`: negative-control baseline (RK4, 185 steps).
- `evaluator/`: pinned evaluator with an analytic reference. Never copied into candidates.
- `optimizer.py`: deterministic conventional proposer. `spec.json` / `spec-negative.json`: experiment contracts.

Everything here is hash-pinned byte for byte (LF line endings, see `../.gitattributes`). After any edit to
`baseline*/` or `evaluator/`, re-pin with `python -B -m hermeslab.experiments pin <dir>`, and record why.
