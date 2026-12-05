from itertools import combinations

MIN_REST_MINUTES = 480


def find_conflicts(shifts):
    """Overlapping or short-rest pairs of shifts per worker, by input position."""
    items = list(shifts)
    out = []
    for (i, a), (j, b) in combinations(enumerate(items), 2):
        if a.worker != b.worker:
            continue
        if a.start < b.end and b.start < a.end:
            out.append(("overlap", a.worker, i, j))
        else:
            gap = b.start - a.end if a.end <= b.start else a.start - b.end
            if gap < MIN_REST_MINUTES:
                out.append(("short-rest", a.worker, i, j))
    return out
