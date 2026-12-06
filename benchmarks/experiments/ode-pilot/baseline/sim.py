"""System under test: fixed-step integrators for x'' = f(x, x'). Not editable by candidates (prohibited path).

The integrator to use and its step count come from config.json, the only file a candidate may change.
``rhs`` is supplied by the evaluator, which counts every call: that count is the cost the experiment minimises.
"""
import json
from pathlib import Path

ORDER = {"euler": 1, "midpoint": 2, "rk4": 4}  # right-hand-side evaluations per step


def load_config(root):
    cfg = json.loads(Path(root, "config.json").read_text(encoding="utf-8"))
    method, steps = cfg["method"], cfg["steps"]
    if method not in ORDER or type(steps) is not int or not 1 <= steps <= 1_000_000:
        raise ValueError(f"unsupported config {cfg!r}")
    return method, steps


def integrate(rhs, x, v, t_end, method, steps):
    h = t_end / steps
    for _ in range(steps):
        if method == "euler":
            dx, dv = rhs(x, v)
            x, v = x + h * dx, v + h * dv
        elif method == "midpoint":
            k1 = rhs(x, v)
            k2 = rhs(x + h / 2 * k1[0], v + h / 2 * k1[1])
            x, v = x + h * k2[0], v + h * k2[1]
        else:
            k1 = rhs(x, v)
            k2 = rhs(x + h / 2 * k1[0], v + h / 2 * k1[1])
            k3 = rhs(x + h / 2 * k2[0], v + h / 2 * k2[1])
            k4 = rhs(x + h * k3[0], v + h * k3[1])
            x += h / 6 * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0])
            v += h / 6 * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1])
    return x, v
