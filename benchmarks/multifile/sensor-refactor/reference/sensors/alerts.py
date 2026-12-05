from . import convert


def alerts_for(readings, limit_c):
    """Positions of readings strictly above limit_c degrees Celsius."""
    return [i for i, (value, unit) in enumerate(readings) if convert.to_celsius(value, unit) > limit_c]
