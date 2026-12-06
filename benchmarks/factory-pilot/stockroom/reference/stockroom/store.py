"""JSON store with atomic replacement."""
import json
import os
import tempfile

from stockroom import model
from stockroom.errors import StockError


def load(path):
    if not os.path.exists(path):
        return model.empty()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not {"seq", "items", "log"} <= data.keys():
            raise ValueError("not a stockroom store")
        return data
    except (OSError, ValueError):
        raise StockError(f"cannot read store {path}") from None


def save(path, data):
    folder = os.path.dirname(os.path.abspath(path))
    fd, temporary = tempfile.mkstemp(prefix=".stockroom-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
