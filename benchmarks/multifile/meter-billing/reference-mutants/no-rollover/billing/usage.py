"""Consumption per meter from register readings."""


def usage_by_meter(readings):
    by_meter = {}
    for r in readings:
        by_meter.setdefault(r.meter, []).append(r)
    used = {}
    for meter, rs in by_meter.items():
        rs = sorted(rs, key=lambda r: r.day)
        used[meter] = sum(cur.value - prev.value for prev, cur in zip(rs, rs[1:]))
    return used
