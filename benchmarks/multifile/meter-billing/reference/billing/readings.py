"""Parse raw meter readings."""
from dataclasses import dataclass
import datetime
import re


@dataclass(frozen=True)
class Reading:
    meter: str
    day: datetime.date
    value: int


def parse_readings(text):
    readings = []
    seen = set()
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        fields = [f.strip() for f in line.split(",")]
        if len(fields) != 3:
            raise ValueError(f"line {number}: expected meter,date,value")
        meter, day, value = fields
        if not meter:
            raise ValueError(f"line {number}: empty meter id")
        try:
            day = datetime.date.fromisoformat(day)
        except ValueError:
            raise ValueError(f"line {number}: bad date {day!r}") from None
        if not re.fullmatch(r"[0-9]+", value):
            raise ValueError(f"line {number}: bad value {value!r}")
        if (meter, day) in seen:
            raise ValueError(f"line {number}: duplicate reading for {meter} on {day}")
        seen.add((meter, day))
        readings.append(Reading(meter, day, int(value)))
    return readings
