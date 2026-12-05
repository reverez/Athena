from itertools import combinations


def find_conflicts(shifts):
    items = sorted(shifts, key=lambda s: (s.start, s.end))
    out = []
    for (i, a), (j, b) in combinations(enumerate(items), 2):
        if a.worker != b.worker:
            continue
        if a.start < b.end and b.start < a.end:
            out.append(("overlap", a.worker, i, j))
        elif b.start - a.end < 480:
            out.append(("short-rest", a.worker, i, j))
    return out
