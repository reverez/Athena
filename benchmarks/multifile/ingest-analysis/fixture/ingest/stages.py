"""Record stages, selected by name."""


def _dedupe(records):
    seen, out = set(), []
    for r in records:
        if r["id"] not in seen:
            seen.add(r["id"])
            out.append(r)
    return out


def _drop_zero(records):
    return [r for r in records if r["qty"] != 0]


def _sort(records):
    return sorted(records, key=lambda r: r["id"])


def _legacy_upper(records):
    return [{**r, "name": r["name"].upper()} for r in records]


STAGES = {"dedupe": _dedupe, "drop_zero": _drop_zero, "sort": _sort}


def apply(records, names):
    for name in names:
        records = STAGES[name](records)
    return records
