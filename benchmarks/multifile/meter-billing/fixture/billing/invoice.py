"""Invoice lines per meter."""
from .readings import parse_readings
from .tariff import charge
from .usage import usage_by_meter


def invoice(text):
    lines = []
    for meter, kwh in usage_by_meter(parse_readings(text)).items():
        lines.append(f"{meter}: {kwh} kWh, ${charge(kwh)}")
    return lines
