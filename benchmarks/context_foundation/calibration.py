"""Bounded offline planned-token calibration using caller-owned pure adapters."""
from dataclasses import dataclass
from fixture import Fixture, MAX_RECORDS, digest, generate


@dataclass(frozen=True)
class Calibration:
    fixture: Fixture
    serialized_input_sha256: str
    planned_tokens: int
    trials: tuple[tuple[int, int], ...]
    status: str


def calibrate(*, seed, case, target, serialize, count_tokens, initial_records=300,
              min_records=30, max_records=MAX_RECORDS, max_trials=12,
              tolerance_ppm=10000):
    """Return closest measured candidate; never infer a backend count.

    serialize(prompt) must return the exact proposed UTF-8 request text.
    count_tokens(text) must be a pinned offline counter for that serialization.
    These trusted adapters must not start engines, make requests or write state.
    The search is heuristic, bounded, and makes no monotonicity guarantee.
    """
    ints = (target, initial_records, min_records, max_records, max_trials, tolerance_ppm)
    if any(type(v) is not int for v in ints):
        raise ValueError("integer calibration limits required")
    if (target <= 0 or not 30 <= min_records <= initial_records <= max_records <= MAX_RECORDS
            or not 1 <= max_trials <= 32 or not 0 <= tolerance_ppm <= 100000):
        raise ValueError("invalid calibration limits")
    if not callable(serialize) or not callable(count_tokens):
        raise ValueError("trusted offline adapters required")
    trials = {}
    best = None
    n = initial_records
    for _ in range(max_trials):
        fixture = generate(seed, n, case)
        serialized = serialize(fixture.prompt)
        if not isinstance(serialized, str) or not serialized:
            raise ValueError("invalid serialized input")
        count = count_tokens(serialized)
        if type(count) is not int or count <= 0:
            raise ValueError("invalid planned token count")
        trials[n] = count
        error = abs(count - target)
        if best is None or (error, n) < best[0]:
            best = ((error, n), fixture, digest(serialized), count)
        if error * 1000000 <= target * tolerance_ppm:
            return Calibration(fixture, digest(serialized), count,
                               tuple(trials.items()), "planned_within_tolerance")
        below = [k for k, v in trials.items() if v < target]
        above = [k for k, v in trials.items() if v > target]
        candidates = []
        if below and above:
            low = min(below, key=lambda k: (target - trials[k], k))
            high = min(above, key=lambda k: (trials[k] - target, k))
            candidates.append((low + high) // 2)
        candidates.extend((n * target // count, min_records, max_records))
        # Deterministic bounded exploration of remaining gaps, even if nonmonotone.
        visited = sorted({min_records, max_records, *trials})
        gaps = sorted(zip(visited, visited[1:]),
                      key=lambda pair: (-(pair[1] - pair[0]), pair[0]))
        candidates.extend((a + b) // 2 for a, b in gaps if b - a > 1)
        candidates = [max(min_records, min(max_records, k)) for k in candidates]
        next_n = next((k for k in candidates if k not in trials), None)
        if next_n is None:
            break
        n = next_n
    _, fixture, serialized_hash, count = best
    return Calibration(fixture, serialized_hash, count, tuple(trials.items()),
                       "planned_outside_tolerance")
