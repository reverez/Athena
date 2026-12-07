"""Consumption per meter from register readings."""


def usage_by_meter(readings):
    last = {}
    used = {}
    for r in readings:
        if r.meter in last:
            used[r.meter] += r.value - last[r.meter]
        else:
            used[r.meter] = 0
        last[r.meter] = r.value
    return used
