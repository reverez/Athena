"""Inventory rules on the plain store dictionary. Callers work on a copy and save only on success."""
import re
from decimal import Decimal

from stockroom import quantities
from stockroom.errors import StockError

SKU = re.compile(r"[A-Z]{3}-\d{4}")
LOCATION = re.compile(r"[A-Z]\d{2}")


def empty():
    return {"version": 1, "seq": 0, "items": {}, "log": []}


def check_sku(sku):
    if not SKU.fullmatch(sku):
        raise StockError(f"invalid SKU '{sku}'")
    return sku


def check_location(location):
    if not LOCATION.fullmatch(location):
        raise StockError(f"invalid location '{location}'")
    return location


def item(data, sku):
    check_sku(sku)
    try:
        return data["items"][sku]
    except KeyError:
        raise StockError(f"unknown SKU {sku}") from None


def total(it):
    return sum((Decimal(q) for q in it["locations"].values()), Decimal(0))


def _log(data, sku, action, qty, location, ref):
    data["seq"] += 1
    data["log"].append({"seq": data["seq"], "sku": sku, "action": action, "qty": str(qty),
                        "location": location, "ref": ref or None})


def _set(it, location, qty):
    if qty == 0:
        it["locations"].pop(location, None)
    else:
        it["locations"][location] = str(qty)
    it["locations"] = dict(sorted(it["locations"].items()))


def add(data, sku, name, unit, reorder_level="0", reorder_qty=None):
    check_sku(sku)
    name = name.strip()
    if not 1 <= len(name) <= 60:
        raise StockError("invalid name")
    level = quantities.parse(reorder_level, unit, allow_zero=True)
    qty = quantities.parse(reorder_qty if reorder_qty is not None else "1", unit)
    if sku in data["items"]:
        raise StockError("SKU already exists")
    data["items"][sku] = {"name": name, "unit": unit, "reorder_level": str(level), "reorder_qty": str(qty),
                          "locations": {}}


def receive(data, sku, qty_text, location, ref=None):
    it = item(data, sku)
    qty = quantities.parse(qty_text, it["unit"])
    check_location(location)
    _set(it, location, Decimal(it["locations"].get(location, "0")) + qty)
    _log(data, sku, "receive", qty, location, ref)
    return it, qty


def _take(data, sku, it, qty, location, action, ref):
    have = Decimal(it["locations"].get(location, "0"))
    if have < qty:
        raise StockError(f"insufficient stock of {sku} at {location} "
                         f"(have {quantities.show(have, it['unit'])}, need {quantities.show(qty, it['unit'])})")
    _set(it, location, have - qty)
    _log(data, sku, action, qty, location, ref)


def issue(data, sku, qty_text, location=None, ref=None):
    it = item(data, sku)
    qty = quantities.parse(qty_text, it["unit"])
    if location is not None:
        _take(data, sku, it, qty, check_location(location), "issue", ref)
        return it, qty
    have = total(it)
    if have < qty:
        raise StockError(f"insufficient stock of {sku} "
                         f"(have {quantities.show(have, it['unit'])}, need {quantities.show(qty, it['unit'])})")
    remaining = qty
    for loc in sorted(it["locations"]):
        if remaining == 0:
            break
        part = min(remaining, Decimal(it["locations"][loc]))
        _take(data, sku, it, part, loc, "issue", ref)
        remaining -= part
    return it, qty


def move(data, sku, qty_text, source, target, ref=None):
    it = item(data, sku)
    qty = quantities.parse(qty_text, it["unit"])
    check_location(source)
    check_location(target)
    if source == target:
        raise StockError("source and destination are the same")
    _take(data, sku, it, qty, source, "move-out", ref)
    _set(it, target, Decimal(it["locations"].get(target, "0")) + qty)
    _log(data, sku, "move-in", qty, target, ref)
    return it, qty


def count(data, sku, location, qty_text, ref=None):
    it = item(data, sku)
    check_location(location)
    qty = quantities.parse(qty_text, it["unit"], allow_zero=True)
    delta = qty - Decimal(it["locations"].get(location, "0"))
    _set(it, location, qty)
    _log(data, sku, "count", delta, location, ref)
    return it, qty


def history(data, sku, limit=None):
    it = item(data, sku)
    entries = [e for e in reversed(data["log"]) if e["sku"] == sku]
    return it, entries[:limit] if limit else entries
