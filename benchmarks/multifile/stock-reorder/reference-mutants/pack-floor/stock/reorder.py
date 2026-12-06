"""Reorder plan from stock, demand and lead times."""
import math

from .demand import daily_demand


def reorder_plan(catalog, on_hand, history, safety_days=2):
    rows = []
    for sku, item in catalog.items():
        if item.discontinued:
            continue
        demand = daily_demand(history.get(sku, []))
        target = math.ceil(demand * (item.lead_days + safety_days))  # Fraction: exact
        units = on_hand.get(sku, 0)
        need = target - units
        if need <= 0:
            continue
        quantity = max(item.pack_size, need // item.pack_size * item.pack_size)
        cover = units / demand if demand > 0 else math.inf
        rows.append((cover, sku, quantity))
    rows.sort(key=lambda r: (r[0], r[1]))
    return [(sku, quantity) for _, sku, quantity in rows]
