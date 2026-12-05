from datetime import date


def parse_date(text):
    """'YYYY-MM-DD' -> datetime.date; anything else raises ValueError."""
    parts = text.split("-")
    if len(parts) != 3 or [len(p) for p in parts] != [4, 2, 2]:
        raise ValueError(f"bad date {text!r}")
    return date(int(parts[0]), int(parts[1]), int(parts[2]))
