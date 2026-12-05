"""Check that relative links in tracked Markdown files point at tracked files or directories.

Portable and read-only: uses `git ls-files`, so it reports links to local-only artifacts (raw logs,
models, live state) that a fresh clone will not contain. Exit 1 if any link is broken.
Usage: python -B scripts/Check-DocLinks.py [--warn-only]
"""
import re
import subprocess
import sys
from pathlib import PurePosixPath

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def main():
    tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n")
    files = {f for f in tracked if f}
    dirs = {str(p) for f in files for p in PurePosixPath(f).parents if str(p) != "."}
    broken = []
    for md in sorted(f for f in files if f.endswith(".md")):
        text = open(md, encoding="utf-8-sig").read()
        for target in LINK.findall(text):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#"):
                continue
            path = target.split("#", 1)[0].rstrip("/")
            if not path:
                continue
            resolved = PurePosixPath(md).parent.joinpath(path)
            parts = []
            for part in resolved.parts:
                if part == "..":
                    if parts:
                        parts.pop()
                elif part != ".":
                    parts.append(part)
            norm = "/".join(parts)
            if norm not in files and norm not in dirs:
                broken.append(f"{md}: {target}")
    for b in broken:
        print("BROKEN " + b)
    print(f"{len(broken)} broken relative links in {sum(f.endswith('.md') for f in files)} Markdown files")
    return 1 if broken and "--warn-only" not in sys.argv else 0


if __name__ == "__main__":
    sys.exit(main())
