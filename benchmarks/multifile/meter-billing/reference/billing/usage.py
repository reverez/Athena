"""Consumption per meter from register readings."""

REGISTER = 100000  # five-digit register: 99999 -> 0


def usage_by_meter(readings):
    by_meter = {}
    for r in readings:
        by_meter.setdefault(r.meter, []).append(r)
    used = {}
    for meter, rs in by_meter.items():
        rs = sorted(rs, key=lambda r: r.day)
        total = 0
        for prev, cur in zip(rs, rs[1:]):
            delta = cur.value - prev.value
            total += delta if delta >= 0 else delta + REGISTER
        used[meter] = total
    return used
