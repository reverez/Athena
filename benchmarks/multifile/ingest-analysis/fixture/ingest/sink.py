"""Output."""
import json


def write_batches(records, path, batch):
    from .pipeline import STAGE_ORDER
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"stages": STAGE_ORDER}) + "\n")
        for start in range(0, len(records), batch):
            _flush(fh, records[start:start + batch])
    return len(records)


def _flush(fh, chunk):
    for record in chunk:
        fh.write(format_record(record) + "\n")


def format_record(record):
    return json.dumps(record, sort_keys=True)


def to_tsv(record):
    return "\t".join(str(record[k]) for k in ("id", "name", "qty"))
