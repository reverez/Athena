"""Held-out verifier for the D1 pilot pack `d1-schema-index` (never exported to the agent).

The runtime runs it as `python -I -B` with the current directory set to a copy of the candidate workspace;
exit status 0 means every requirement held. It reads only files of the frozen source snapshot and writes nothing.

Requirements, all machine-checked:
1. Every source file other than docs/runtime-interfaces.md is byte-identical to the frozen snapshot.
2. docs/runtime-interfaces.md ends with exactly one section headed `## Receipt schema identifiers`; before it,
   every non-blank line of the original file is still there, unchanged and in order, and nothing is added.
   A UTF-8 byte order mark and CRLF line ends are accepted.
3. The section holds at most two lines of introduction, then one Markdown table and nothing after it: no code
   fence, HTML comment, indented table or link anywhere in the section. Table lines start with `|`; the header
   is `| Identifier | Defined in | Purpose |`, then a separator row.
4. The table has exactly one row for each `athena.` schema identifier defined in the snapshot:
   `identifier` | `defining/file.py` | purpose. No other rows and no duplicates; the defining file is exact,
   with forward slashes; the purpose has at least three words, at most 200 characters and does not repeat the
   identifier.
The accuracy of each purpose and of the introduction is for the human reviewer; it is not graded here.
"""
# hermeslab.runner has put the candidate copy on sys.path (first, before its import-path fix; last after it).
# Drop it before importing anything not already loaded, so a workspace file such as hashlib.py or re.py cannot
# replace a module this verifier uses. os and sys are loaded by the runner's command before it changes sys.path.
import os
import sys

_WORKSPACE = os.path.normcase(os.path.abspath(os.getcwd()))
sys.path[:] = [p for p in sys.path if p and os.path.normcase(os.path.abspath(p)) != _WORKSPACE]

import hashlib  # noqa: E402
import re  # noqa: E402
from pathlib import Path  # noqa: E402

DOC = "docs/runtime-interfaces.md"
HEADING = "## Receipt schema identifiers"
HEADER = ["Identifier", "Defined in", "Purpose"]
ORIGINAL_SHA256 = "2b568e6248323585aab960ce23de19b580e9fe214250d156f7c3366c0088a5c0"
# sha256 over the original document's 99 non-blank lines, LF line ends, joined by one line feed.
KEPT_SHA256 = "c96ac3c01fa2ee1e779db10c9a7c7efba7e04bfd2434f86582ae57805fe21565"
UNCHANGED = {
    "benchmarks/isolation_probes/exp12.py": "9cfe5d61ad30e860dcbc0624a89f28c87d77510a31c7b628d555f154d6e1c8f4",
    "benchmarks/selfdev_git_export/export.py": "3fd0281cf88334c8271bacedeb50a9e92b066edd0a9b3fbf0b58386041402b6a",
    "benchmarks/selfdev_pipeline/pilot.py": "4a08f82d08711001c8da557fdaa150aca576a8a260c62928e70799a044d3674d",
    "benchmarks/selfdev_pipeline/pipeline.py": "050d48ee4f36c91e14b864b571604edf87cd8c3260d6c53dddc0c5e0c6edcbc7",
    "benchmarks/selfdev_settlement/settlement.py": "16181f2ef359d386e9c64682ff75cc76f4a793fbceb70d5aa7c437db9566acf0",
    "benchmarks/selfdev_taskpack/taskpack.py": "6e1669f2a550a17c58f946d10586945378da951c0603cd6d5aa4294c27597fc9",
    "factory/scope_audit.py": "a6a21360ce57af4474c9a762b8f1015b656426d8cc5b58f69161dba99d4159b4",
    "factory/scope_history.py": "cd0335c9167919e1867e51fb0c70341002df67b130cc94944073b9dd0c602e53",
    "factory/scope_inspect.py": "137fcb5249f9e95e521cbb5b1062a4de195ed735e1406843b30d489a917c75b6",
    "factory/scope_plan.py": "f3062e73bb8225aca02f937ec5a382d5096b02a8f36b4e3f54ef37c4ba41b3c5",
    "factory/scope_receipts.py": "79e98b043fb015e50c85e5d15f6fc0f19203ba6ded127cdac722b5ee2b41b32d",
    "factory/scope_task.py": "4a6342b3152696360743c704a40450c00f95680276f11c73853e1614f3e9e37f",
    "hermeslab/experiments/ledger.py": "61b03d594a36030aaf4d660248f000f90de0bd228865e478ed8e1a308955f020",
    "hermeslab/experiments/spec.py": "5a859e90d45c21ed11dafcb5b279fffdd1a1a47da1366cbadf78ce4f361da572",
}
# The answer key, written by the Lead from the frozen snapshot and cross-checked by test_pack.py against an
# independent scan of the same commit.
EXPECTED = {
    "athena.exp12-observation.v1": "benchmarks/isolation_probes/exp12.py",
    "athena.factory-inspect-transition/1": "factory/scope_inspect.py",
    "athena.factory-scope-audit/1": "factory/scope_audit.py",
    "athena.factory-scope-plan/1": "factory/scope_plan.py",
    "athena.scope-attempt-finish/1": "factory/scope_receipts.py",
    "athena.scope-attempt-start/1": "factory/scope_receipts.py",
    "athena.selfdev-custody-entry.v1": "benchmarks/selfdev_pipeline/pilot.py",
    "athena.selfdev-custody-record.v1": "benchmarks/selfdev_pipeline/pipeline.py",
    "athena.selfdev-git-source/1": "benchmarks/selfdev_git_export/export.py",
    "athena.selfdev-history-binding.v1": "benchmarks/selfdev_pipeline/pipeline.py",
    "athena.selfdev-prepared-task.v1": "benchmarks/selfdev_pipeline/pipeline.py",
    "athena.selfdev-run-record.v1": "benchmarks/selfdev_pipeline/pipeline.py",
    "athena.selfdev-taskpack/1": "benchmarks/selfdev_taskpack/taskpack.py",
    "athena.settlement-observer/1": "benchmarks/selfdev_settlement/settlement.py",
}
MAX_DOC_BYTES = 64 * 1024
MAX_INTRO_LINES = 2
SEPARATOR = re.compile(r"\|(\s*:?-+:?\s*\|)+")
CODE = re.compile(r"`([^`\s]+)`")
WORD = re.compile(r"[A-Za-z]{2,}")
FORBIDDEN = ("```", "~~~", "<!--", "-->", "http://", "https://", "<table", "<pre")


class Failed(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Failed(message)


def read(name, limit=MAX_DOC_BYTES):
    path = Path(name)
    require(path.is_file() and not path.is_symlink(), f"{name} is missing or not a plain file")
    raw = path.read_bytes()
    require(len(raw) <= limit, f"{name} is too large")
    return raw


def lines_of(raw, name):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Failed(f"{name} is not UTF-8") from None
    return text.replace("\r\n", "\n").split("\n")


def code_cell(cell):
    found = CODE.fullmatch(cell.strip())
    return found.group(1) if found else None


def split_doc(lines):
    starts = [i for i, line in enumerate(lines) if line == HEADING]
    require(len(starts) == 1, f"expected exactly one '{HEADING}' heading, found {len(starts)}")
    start = starts[0]
    section = lines[start + 1:]
    require(not any(line.lstrip().startswith("#") for line in section),
            "the new section must be the last part of the document, with no heading after it")
    return lines[:start], section


def cells(line):
    require(line.startswith("|"), "a table line does not start with '|'")
    body = line[1:-1] if line.endswith("|") and len(line) > 1 else line[1:]
    return [c.strip() for c in body.split("|")]


def table(section):
    for line in section:
        lowered = line.lower()
        require(not any(mark in lowered for mark in FORBIDDEN),
                "the section holds a code fence, HTML comment, HTML block or link")
        require(not (line[:1].isspace() and "|" in line), "an indented table line is a code block")
    content = [(i, line) for i, line in enumerate(section) if line.strip()]
    first = next((n for n, (_, line) in enumerate(content) if line.startswith("|")), None)
    require(first is not None, "the section has no table")
    require(first <= MAX_INTRO_LINES, "more than two lines of introduction before the table")
    rows = content[first:]
    require(all(line.startswith("|") for _, line in rows), "text after the table")
    require([i for i, _ in rows] == list(range(rows[0][0], rows[0][0] + len(rows))),
            "the table is interrupted by blank lines")
    require(len(rows) >= 3, "the table has no header, separator and rows")
    require(cells(rows[0][1]) == HEADER, "the table header must be | Identifier | Defined in | Purpose |")
    require(SEPARATOR.fullmatch(rows[1][1].strip() + ("" if rows[1][1].strip().endswith("|") else "|"))
            is not None, "the table's second line is not a header separator")
    found = []
    for _, line in rows[2:]:
        row = cells(line)
        require(len(row) == 3, "each row must have exactly three cells: identifier, defining file, purpose")
        found.append(row)
    return found


def kept_digest(lines):
    return hashlib.sha256(chr(10).join(line for line in lines if line.strip()).encode("utf-8")).hexdigest()


def check():
    for name, digest in UNCHANGED.items():
        require(hashlib.sha256(read(name, 1 << 20)).hexdigest() == digest, f"{name} changed")
    raw = read(DOC)
    require(hashlib.sha256(raw).hexdigest() != ORIGINAL_SHA256, f"{DOC} is unchanged")
    before, section = split_doc(lines_of(raw, DOC))
    require(kept_digest(before) == KEPT_SHA256,
            "text outside the new section was changed, removed, reordered or added")
    seen = {}
    for identifier_cell, file_cell, purpose in table(section):
        identifier, defined_in = code_cell(identifier_cell), code_cell(file_cell)
        require(identifier is not None and defined_in is not None,
                "identifier and defining file must each be one `code` span")
        require(identifier in EXPECTED, f"unexpected identifier row: {identifier}")
        require(identifier not in seen, f"duplicate row: {identifier}")
        require(defined_in == EXPECTED[identifier], f"wrong defining file for {identifier}")
        require(len(WORD.findall(purpose)) >= 3 and len(purpose) <= 200 and identifier not in purpose,
                f"purpose for {identifier} must be a sentence of at least three words and at most 200 characters")
        seen[identifier] = defined_in
    missing = sorted(set(EXPECTED) - set(seen))
    require(not missing, "missing identifiers: " + ", ".join(missing))


def main():
    try:
        check()
    except (Failed, OSError) as exc:
        print("FAIL:", exc)
        return 1
    print("PASS: all requirements held")
    return 0


if __name__ == "__main__":
    sys.exit(main())
