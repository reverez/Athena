GRAMS_PER_UNIT = {"g": 1.0, "kg": 1000.0, "lb": 453.59237}


def to_grams(value, unit):
    try:
        return value * GRAMS_PER_UNIT[unit.strip()]
    except KeyError:
        raise ValueError(f"unknown unit {unit!r}") from None
