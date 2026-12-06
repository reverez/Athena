"""Tiered electricity tariff."""
from decimal import ROUND_HALF_UP, Decimal

STANDING = Decimal("5.00")
TIERS = ((100, Decimal("0.20")), (300, Decimal("0.25")), (None, Decimal("0.3175")))


def charge(kwh):
    total, lower = STANDING, 0
    for upper, rate in TIERS:
        top = kwh if upper is None else min(kwh, upper)
        if top > lower:
            total += (top - lower) * rate
        if upper is None or kwh <= upper:
            break
        lower = upper
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
