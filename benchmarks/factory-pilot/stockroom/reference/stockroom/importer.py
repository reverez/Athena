"""All-or-nothing CSV receipt import."""
import csv
import io

from stockroom import model
from stockroom.errors import StockError

HEADER = ["sku", "qty", "location", "ref"]


def import_receipts(data, path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        raise StockError(f"cannot read {path}") from None
    reader = csv.reader(io.StringIO(text))
    count = 0
    for row in reader:
        line = reader.line_num
        if line == 1:
            if [c.strip() for c in row] != HEADER:
                raise StockError("line 1: expected header sku,qty,location,ref")
            continue
        if not row or all(not c.strip() for c in row):
            continue
        if len(row) != 4:
            raise StockError(f"line {line}: expected 4 fields")
        sku, qty, location, ref = (c.strip() for c in row)
        try:
            model.receive(data, sku, qty, location, ref or None)
        except StockError as e:
            raise StockError(f"line {line}: {e}") from None
        count += 1
    return count
