import re
from collections import namedtuple

from .units import to_grams

Parcel = namedtuple("Parcel", "dest grams")
_WEIGHT = re.compile(r"\s*(\d+(?:\.\d*)?|\.\d+)\s*([A-Za-z]+)\s*")


def parse_line(line, number=1):
    try:
        dest, weight = line.split(";", 1)
        match = _WEIGHT.fullmatch(weight)
        if not dest.strip() or not match:
            raise ValueError("expected DEST;WEIGHT UNIT")
        return Parcel(dest.strip().upper(), to_grams(float(match.group(1)), match.group(2)))
    except ValueError as e:
        raise ValueError(f"line {number}: {e}") from None


def parse_lines(lines):
    kept = [line for line in lines if line.strip() and not line.strip().startswith("#")]
    return [parse_line(line, number) for number, line in enumerate(kept, 1)]
