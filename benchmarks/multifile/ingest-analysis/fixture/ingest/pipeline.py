"""The ingest pipeline."""
from pathlib import Path

from . import sink, stages
from .errors import IngestError, ParseError
from .parse import parse_lines
from .settings import load_settings

STAGE_ORDER = ["dedupe", "drop_zero", "sort"]


def run(src, dest, user=None):
    settings = load_settings(user)
    lines = Path(src).read_text(encoding="utf-8").splitlines()
    try:
        records = parse_lines(lines, settings)
    except ParseError as e:
        raise IngestError(f"{src}: {e}") from e
    records = stages.apply(records, STAGE_ORDER)
    return sink.write_batches(records, dest, settings["batch"])
