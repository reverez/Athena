"""Consumption per meter from register readings."""

REGISTER = 100000


def usage_by_meter(readings):
    last, used = {}, {}
    for r in readings:  # input order, not day order
        if r.meter in last:
            delta = r.value - last[r.meter]
            used[r.meter] += delta if delta >= 0 else delta + REGISTER
        else:
            used[r.meter] = 0
        last[r.meter] = r.value
    return used
