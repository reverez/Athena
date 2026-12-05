from . import convert


def average_celsius(readings):
    """Mean temperature in Celsius of (value, unit) readings, rounded to 2 decimals; None if empty."""
    values = [convert.to_celsius(value, unit) for value, unit in readings]
    if not values:
        return None
    return round(sum(values) / len(values), 2)
