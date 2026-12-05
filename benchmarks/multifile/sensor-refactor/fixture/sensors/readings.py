def average_celsius(readings):
    """Mean temperature in Celsius of (value, unit) readings, rounded to 2 decimals."""
    total, count = 0.0, 0
    for value, unit in readings:
        if unit == "C":
            c = value
        elif unit == "F":
            c = (value - 32) * 5 / 9
        elif unit == "K":
            c = value + 273.15
        total += c
        count += 1
    return round(total / count, 2)
