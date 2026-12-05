def to_celsius(value, unit):
    key = unit.strip().upper()
    if key == "C":
        return value
    if key == "F":
        return (value - 32) * 5 / 9
    if key == "K":
        return value - 273.15
    raise ValueError(f"unknown unit {unit!r}")
