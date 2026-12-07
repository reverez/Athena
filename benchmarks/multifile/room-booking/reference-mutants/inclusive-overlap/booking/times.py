"""Time spans within one day."""
from dataclasses import dataclass
import re

_SPAN = re.compile(r"([0-9]{2}):([0-9]{2})\s*-\s*([0-9]{2}):([0-9]{2})")


@dataclass(frozen=True)
class Span:
    start: int
    end: int

    def overlaps(self, other):
        return self.start <= other.end and other.start <= self.end

    def __str__(self):
        return f"{_hhmm(self.start)}-{_hhmm(self.end)}"


def _hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def parse_span(text):
    """'HH:MM-HH:MM' -> Span; ValueError("bad span: <repr>") on anything else."""
    m = _SPAN.fullmatch(text.strip())
    if not m:
        raise ValueError(f"bad span: {text!r}")
    sh, sm, eh, em = (int(g) for g in m.groups())
    start_ok = sh <= 23 and sm <= 59
    end_ok = (eh <= 23 and em <= 59) or (eh, em) == (24, 0)
    start, end = sh * 60 + sm, eh * 60 + em
    if not (start_ok and end_ok and end > start):
        raise ValueError(f"bad span: {text!r}")
    return Span(start, end)
