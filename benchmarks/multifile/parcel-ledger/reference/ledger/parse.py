import re
from collections import namedtuple

from .units import to_grams

Parcel = namedtuple("Parcel", "dest grams")
_WEIGHT = re.compile(r"\s*(\d+(?:\.\d*)?|\.\d+)\s*([A-Za-z]+)\s*")


def parse_line(line, number=1):
    """Parse one manifest line such as 'OSL; 1.5 kg'."""
    try:
        dest, weight = line.split(";", 1)
        match = _WEIGHT.fullmatch(weight)
        if not dest.strip() or not match:
            raise ValueError("expected DEST;WEIGHT UNIT")
        return Parcel(dest.strip().upper(), to_grams(float(match.group(1)), match.group(2)))
    except ValueError as e:
        raise ValueError(f"line {number}: {e}") from None


def parse_lines(lines):
    parcels = []
    for number, line in enumerate(lines, 1):
        text = line.strip()
        if text and not text.startswith("#"):
            parcels.append(parse_line(line, number))
    return parcels
