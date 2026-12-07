"""Line parsing."""
from .errors import ParseError


def parse_line(line, delimiter):
    parts = line.split(delimiter)
    if len(parts) != 3:
        raise ValueError(f"expected 3 fields, got {len(parts)}")
    record_id, name, qty = parts
    return {"id": record_id, "name": name.strip(), "qty": int(qty)}


def parse_lines(lines, settings):
    records = []
    for number, line in enumerate(lines, 1):
        if settings["skip_header"] and number == 1:
            continue
        try:
            records.append(parse_line(line, settings["delimiter"]))
        except ValueError as e:
            raise ParseError(f"line {number}: {e}") from e
    return records
