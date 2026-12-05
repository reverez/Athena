from .parse import parse_lines


def totals_by_destination(lines):
    """Total grams per destination, rounded once after summing."""
    totals = {}
    for parcel in parse_lines(lines):
        totals[parcel.dest] = totals.get(parcel.dest, 0.0) + parcel.grams
    return {dest: round(grams) for dest, grams in totals.items()}
