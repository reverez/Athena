"""Read-only views: list, JSON and the reorder report."""
from decimal import Decimal

from stockroom import model, quantities


def rows(data):
    for sku in sorted(data["items"]):
        it = data["items"][sku]
        yield sku, it, model.total(it)


def list_lines(data):
    return [f"{sku} {quantities.show(t, it['unit'])} {it['unit']} {it['name']}" for sku, it, t in rows(data)]


def list_json(data):
    return [{"sku": sku, "name": it["name"], "unit": it["unit"], "total": quantities.show(t, it["unit"]),
             "locations": {loc: quantities.show(q, it["unit"]) for loc, q in sorted(it["locations"].items())}}
            for sku, it, t in rows(data)]


def order_quantity(total, level, step):
    if step <= 0:
        raise ValueError("reorder quantity must be positive")
    multiples = (level - total) // step + 1
    return multiples * step


def low_lines(data):
    out = []
    for sku, it, t in rows(data):
        level, step = Decimal(it["reorder_level"]), Decimal(it["reorder_qty"])
        if level > 0 and t <= level:
            unit = it["unit"]
            out.append(f"{sku} {quantities.show(t, unit)} {quantities.show(order_quantity(t, level, step), unit)} {unit}")
    return out
