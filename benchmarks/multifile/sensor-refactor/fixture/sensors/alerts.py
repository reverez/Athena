def alerts_for(readings, limit_c):
    """Positions of readings above limit_c degrees Celsius."""
    out = []
    for i, (value, unit) in enumerate(readings):
        if unit == "F":
            c = (value - 32) / 1.8
        elif unit == "K":
            c = value - 273.15
        else:
            c = value
        if c >= limit_c:
            out.append(i)
    return out
