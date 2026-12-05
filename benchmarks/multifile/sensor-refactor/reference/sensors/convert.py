ABSOLUTE_ZERO_C = -273.15


def to_celsius(value, unit):
    """Convert a temperature to Celsius. Units C, F, K (case-insensitive)."""
    key = unit.strip().upper()
    if key == "C":
        c = value
    elif key == "F":
        c = (value - 32) * 5 / 9
    elif key == "K":
        c = value - 273.15
    else:
        raise ValueError(f"unknown unit {unit!r}")
    if c < ABSOLUTE_ZERO_C:
        raise ValueError(f"{value} {unit} is below absolute zero")
    return c
