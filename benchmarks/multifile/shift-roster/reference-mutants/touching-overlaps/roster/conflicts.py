from itertools import combinations


def find_conflicts(shifts):
    items = list(shifts)
    out = []
    for (i, a), (j, b) in combinations(enumerate(items), 2):
        if a.worker != b.worker:
            continue
        if a.start <= b.end and b.start <= a.end:
            out.append(("overlap", a.worker, i, j))
        else:
            gap = b.start - a.end if a.end <= b.start else a.start - b.end
            if gap < 480:
                out.append(("short-rest", a.worker, i, j))
    return out
