"""Product catalog."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    sku: str
    pack_size: int
    lead_days: int
    discontinued: bool = False


def load_catalog(rows):
    """rows: iterable of dicts with sku, pack_size, lead_days and optional discontinued. Returns {sku: Item}."""
    catalog = {}
    for row in rows:
        item = Item(str(row["sku"]), int(row["pack_size"]), int(row["lead_days"]), bool(row.get("discontinued", False)))
        if item.pack_size < 1 or item.lead_days < 0:
            raise ValueError(f"{item.sku}: pack_size must be >= 1 and lead_days >= 0")
        if item.sku in catalog:
            raise ValueError(f"{item.sku}: duplicate sku")
        catalog[item.sku] = item
    return catalog
