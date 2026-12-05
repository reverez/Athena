from .parse import parse_lines


def totals_by_destination(lines):
    """Total grams per destination."""
    totals = {}
    for parcel in parse_lines(lines):
        totals[parcel.dest] = totals.get(parcel.dest, 0) + round(parcel.grams)
    return totals
