"""Exact quantities: parsing and display per unit."""
import re
from decimal import Decimal

from stockroom.errors import StockError

UNITS = ("pcs", "m", "kg")
_DECIMAL = re.compile(r"\d+(\.\d{1,2})?")
_WHOLE = re.compile(r"\d+")


def parse(text, unit, allow_zero=False):
    pattern = _WHOLE if unit == "pcs" else _DECIMAL
    if not isinstance(text, str) or not pattern.fullmatch(text):
        raise StockError(f"invalid quantity '{text}'")
    value = Decimal(text)
    if value == 0 and not allow_zero:
        raise StockError(f"invalid quantity '{text}'")
    return value


def show(value, unit):
    value = Decimal(value)
    return str(int(value)) if unit == "pcs" else f"{value:.2f}"


def show_signed(value, unit):
    value = Decimal(value)
    return ("-" if value < 0 else "+") + show(abs(value), unit)
