"""Time spans within one day."""


def parse_span(text):
    """'HH:MM-HH:MM' -> (start_minutes, end_minutes)."""
    start, end = text.split("-")
    return _minutes(start), _minutes(end)


def _minutes(hhmm):
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)
