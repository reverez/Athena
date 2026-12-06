"""Tiered electricity tariff."""
from decimal import Decimal

STANDING = 5.00


def charge(kwh):
    if kwh <= 100:
        rate = 0.20
    elif kwh <= 300:
        rate = 0.25
    else:
        rate = 0.3175
    return Decimal(str(round(kwh * rate + STANDING, 2)))
