"""Parse raw meter readings."""
from dataclasses import dataclass
import datetime


@dataclass(frozen=True)
class Reading:
    meter: str
    day: datetime.date
    value: int


def parse_readings(text):
    readings = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        fields = [f.strip() for f in line.split(",")]
        if len(fields) != 3:
            raise ValueError(f"line {number}: expected meter,date,value")
        meter, day, value = fields
        readings.append(Reading(meter, datetime.date.fromisoformat(day), int(value)))
    return readings
