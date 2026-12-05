from collections import namedtuple

from .units import to_grams

Parcel = namedtuple("Parcel", "dest grams")


def parse_line(line):
    """Parse one manifest line such as 'OSL; 1.5 kg'."""
    dest, weight = line.split(";")
    number, unit = weight.split(" ")
    return Parcel(dest, to_grams(float(number), unit))


def parse_lines(lines):
    return [parse_line(line) for line in lines]
