"""Public stage-A check: the Spec Kit documents exist and are filled in (structure only, not quality).

    python -B specs/_templates/check_docs.py specs/001-stockroom

Athena validates the documents fully when they are submitted with `hermeslab task submit --draft`.
"""
import re
import sys
from pathlib import Path

PLACEHOLDER = re.compile(r"\[(?:FEATURE(?: NAME)?|Brief Title|NEEDS CLARIFICATION[^\]]*)\]|<[a-z][^>]*>")


def main(folder):
    d, problems = Path(folder), []
    texts = {}
    for name in ("spec.md", "plan.md", "tasks.md"):
        p = d / name
        if not p.is_file():
            problems.append(f"{p} is missing")
            continue
        texts[name] = re.sub(r"<!--.*?-->", "", p.read_text(encoding="utf-8"), flags=re.S)
        for m in PLACEHOLDER.findall(texts[name]):
            problems.append(f"{name}: unfilled placeholder {m}")
    if "spec.md" in texts and len(re.findall(r"\*\*FR-\d{3}\*\*", texts["spec.md"])) < 5:
        problems.append("spec.md: expected at least 5 **FR-###** requirements")
    if "plan.md" in texts and not re.search(r"^## Acceptance Commands\s*\n(?:.*\n)*?\s*[-*]\s*`[^`]+`",
                                            texts["plan.md"], re.M):
        problems.append("plan.md: needs an '## Acceptance Commands' section with a `command` item")
    if "tasks.md" in texts and len(re.findall(r"^\s*[-*]\s*\[ \]\s*T\d{3}", texts["tasks.md"], re.M)) < 3:
        problems.append("tasks.md: expected at least 3 open tasks like '- [ ] T001 ...'")
    for p in problems:
        print(p)
    print("DOCS OK" if not problems else f"{len(problems)} problem(s)")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "specs/001-stockroom"))
