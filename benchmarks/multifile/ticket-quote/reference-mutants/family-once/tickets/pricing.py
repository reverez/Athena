from .catalog import PRICES

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
FAMILY_CENTS = 3000
MAX_TICKETS = 20


def quote(order, day):
    if day not in DAYS:
        raise ValueError(f"bad day: {day}")
    tickets = sum(order.values())
    if tickets > MAX_TICKETS:
        raise ValueError("too many tickets")
    prices = dict(PRICES)
    if day == "tue":
        prices["senior"] = 455
    adults, children = order.get("adult", 0), order.get("child", 0)
    families = 1 if adults >= 2 and children >= 2 else 0
    total = (families * FAMILY_CENTS + (adults - 2 * families) * prices["adult"]
             + (children - 2 * families) * prices["child"] + order.get("senior", 0) * prices["senior"])
    if tickets >= 10:
        total -= total * 10 // 100
    return total
