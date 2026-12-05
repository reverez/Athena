GRAMS_PER_UNIT = {"g": 1.0, "kg": 1000.0, "lb": 453.59237, "oz": 28.349523125}


def to_grams(value, unit):
    """Convert a weight in the given unit to grams."""
    try:
        return value * GRAMS_PER_UNIT[unit.strip().lower()]
    except KeyError:
        raise ValueError(f"unknown unit {unit!r}") from None
