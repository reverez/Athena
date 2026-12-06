from .catalog import PRICES


def parse_order(text):
    """Parse '<count> <type>' lines into {type: count}."""
    order = {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 2:
            raise ValueError(f"line {n}: bad line")
        count, kind = parts[0], parts[1].lower()
        if not count.isdigit() or int(count) < 1:
            raise ValueError(f"line {n}: bad count")
        if kind not in PRICES:
            raise ValueError(f"line {n}: unknown ticket type {kind}")
        order[kind] = order.get(kind, 0) + int(count)
    return order
