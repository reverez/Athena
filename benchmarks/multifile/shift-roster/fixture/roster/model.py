from collections import namedtuple

from .timeutil import to_minutes

MINUTES_PER_DAY = 1440

Shift = namedtuple("Shift", "worker day start end")


def parse_shift(worker, day, start, end):
    """Build a Shift; start/end become absolute minutes from day 0 at 00:00.

    An end at or before the start means the shift finishes on the next day.
    """
    if not isinstance(day, int) or day < 0:
        raise ValueError(f"bad day {day!r}")
    s = day * MINUTES_PER_DAY + to_minutes(start)
    e = day * MINUTES_PER_DAY + to_minutes(end)
    if e <= s:
        e += MINUTES_PER_DAY
    return Shift(worker, day, s, e)
