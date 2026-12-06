"""Toy optimisation target: sum a list of integers. Deliberately wasteful baseline.

The evaluator counts work units through ``counter.tick()``; that count is the primary metric, so the fixture is
fully deterministic (no wall-clock timing).
"""


def solve(xs, counter):
    total = 0
    for i in range(len(xs)):
        partial = 0
        for j in range(i + 1):  # recomputes every prefix: quadratic work
            counter.tick()
            partial += xs[j]
        total = partial
    return total
