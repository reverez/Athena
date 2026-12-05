from . import convert


def average_celsius(readings):
    values = [convert.to_celsius(value, unit) for value, unit in readings]
    return round(sum(values) / len(values), 2)
