"""Hidden checks for ingest-analysis. Never copied into the agent's workspace."""
import json
from pathlib import Path
import sys

passed, failed = 0, []


def answer(key):
    return json.loads(Path("analysis.json").read_text(encoding="utf-8"))[key]


def check(note, fn):
    global passed
    try:
        fn()
        passed += 1
    except Exception as e:  # noqa: BLE001 - every check is independent
        failed.append(f"{note}: {e!r}")


def eq(key, want, note):
    def fn():
        got = answer(key)
        assert got == want, (got, want)
    check(note, fn)


eq("default_batch", 250, "the standard profile overrides the built-in batch default")
eq("malformed_line_exception", "IngestError", "run rewraps the ParseError")
eq("write_call_chain", ["pipeline.run", "sink.write_batches", "sink._flush"], "call chain to the record writer")
eq("import_cycle", ["pipeline", "sink"], "the lazy import in sink closes a cycle with pipeline")
eq("dead_functions", ["settings.legacy_settings", "sink.to_tsv", "stages._legacy_upper"],
   "dead functions exactly (stages in the dispatch table are live)")
eq("duplicate_bug_function", "parse.parse_line", "the id is not stripped where the line is split")
eq("sample_records_written", 3, "the current code writes the padded duplicate id")
for line in failed:
    print("FAIL", line)
print(f"{passed}/{passed + len(failed)} hidden checks passed")
sys.exit(1 if failed else 0)
