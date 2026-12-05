from .convert import to_celsius


def alerts_for(readings, limit_c):
    out = []
    for i, (value, unit) in enumerate(readings):
        key = unit.strip().upper()
        if key == "F":
            c = (value - 32) * 5 / 9
        elif key == "K":
            c = value - 273.15
        else:
            c = to_celsius(value, unit)
        if c > limit_c:
            out.append(i)
    return out
