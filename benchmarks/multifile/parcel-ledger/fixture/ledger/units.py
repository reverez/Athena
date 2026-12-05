GRAMS_PER_UNIT = {"g": 1.0, "kg": 1000.0}


def to_grams(value, unit):
    """Convert a weight in the given unit to grams."""
    return value * GRAMS_PER_UNIT[unit]
