"""Tiered electricity tariff."""
from decimal import Decimal


def charge(kwh):
    total = 5.00 + min(kwh, 100) * 0.20
    if kwh > 100:
        total += (min(kwh, 300) - 100) * 0.25
    if kwh > 300:
        total += (kwh - 300) * 0.3175
    return Decimal(str(round(total, 2)))
