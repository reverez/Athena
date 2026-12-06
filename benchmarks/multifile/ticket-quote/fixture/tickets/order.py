from .catalog import PRICES


def parse_order(text):
    """Parse '<count> <type>' lines into {type: count}."""
    order = {}
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        count, kind = line.split()
        if kind not in PRICES:
            raise ValueError(f"line {n}: unknown ticket type {kind}")
        order[kind] = int(count)
    return order
