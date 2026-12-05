def to_minutes(text):
    """'HH:MM' -> minutes after midnight. Raises ValueError if malformed or out of range."""
    hours, minutes = text.split(":")
    h, m = int(hours), int(minutes)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"bad time {text!r}")
    return h * 60 + m
