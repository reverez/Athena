"""Invoice lines per meter."""
from .readings import parse_readings
from .tariff import charge
from .usage import usage_by_meter


def invoice(text):
    used = usage_by_meter(parse_readings(text))
    return [f"{meter}: {used[meter]} kWh, ${charge(used[meter]):.2f}" for meter in sorted(used)]
