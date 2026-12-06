"""Offline reader for GitHub Spec Kit feature documents (spec.md, plan.md, tasks.md).

Spec Kit is *not* a dependency: this module reads the markdown layout its templates produce
(pinned in speckit-pin.json) and the lighter templates in factory/templates. No ``specify`` binary,
no network and no third-party packages are needed.
"""
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

PIN_FILE = Path(__file__).with_name("speckit-pin.json")

# "- [ ] T012 [P] [US1] Create model in src/models/user.py (depends on T010, T011)"
TASK_RE = re.compile(r"^\s*[-*]\s*\[(?P<done>[ xX])\]\s*(?P<id>T\d{3,})\b\s*(?P<rest>.*)$")
TAG_RE = re.compile(r"^\[(?P<tag>[^\]]+)\]\s*")
DEPENDS_RE = re.compile(r"\((?:depends on|after)\s+(?P<ids>T\d{3,}(?:\s*(?:,|and)\s*T\d{3,})*)\)", re.I)
# Recognise the source extensions the mapper documents. Quotes preserve spaces in a path.
PATH_SUFFIX = r"\.(?:py|md|toml|cfg|ini|json|txt|csv|ps1|cmd|yml|yaml)"
PATH_RE = re.compile(rf"(?<![\w.~:/\\-])[\w.~:/\\-]+{PATH_SUFFIX}\b(?![/\\]|\.[\w])", re.I)
QUOTED_RE = re.compile(r'''`([^`]+)`|"([^"]+)"|(?<!\w)'([^']+)'(?!\w)''')
PATH_END_RE = re.compile(PATH_SUFFIX + r"$", re.I)
LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)")
PHASE_RE = re.compile(r"^##\s+(?:Phase\s+(?P<num>[\w.]+)\s*[:\-—]\s*)?(?P<title>.+?)\s*$")
REQ_RE = re.compile(r"^\s*[-*]\s*\*\*(?P<id>(?:FR|NFR|SC)-\d{3,})\*\*\s*:?\s*(?P<text>.*)$")
SCENARIO_RE = re.compile(r"^\s*\d+\.\s*\*\*Given\*\*.*$")
STORY_RE = re.compile(r"^###\s+User Story\s+(?P<n>\d+)\s*[-—:]\s*(?P<title>.+?)(?:\s*\(Priority:\s*(?P<prio>P\d)\))?\s*$")
UNRESOLVED_RE = re.compile(r"\[NEEDS CLARIFICATION[^\]]*\]")
# Unfilled template placeholders such as [FEATURE NAME] or [###-feature-name].
PLACEHOLDER_RE = re.compile(r"\[(?:FEATURE(?: NAME)?|###-feature-name|DATE|Brief Title|Title|language|framework)\]")
ACCEPT_HEADING_RE = re.compile(r"^##\s+Acceptance Commands\s*$", re.I)


class SpecParseError(ValueError):
    pass


def load_pin():
    return json.loads(PIN_FILE.read_text(encoding="utf-8"))


def local_specify():
    """Report whether a ``specify`` executable is already on PATH. Never installs or runs it."""
    path = shutil.which("specify")
    return {"present": bool(path), "path": path,
            "note": "not executed; version must be checked by the owner against the pin before any trial"}


@dataclass
class SpecTask:
    id: str
    description: str
    phase: str
    phase_index: int
    parallel: bool = False
    story: str = None
    done: bool = False
    depends_on: list = field(default_factory=list)
    files: list = field(default_factory=list)


@dataclass
class Feature:
    title: str
    summary: str
    requirements: list            # [(id, text)]
    scenarios: list               # ["Given ..., When ..., Then ..."]
    stories: list                 # [(n, title, priority)]
    tasks: list                   # [SpecTask]
    acceptance: list              # ["command", ...] from plan.md "## Acceptance Commands"
    technical_context: dict       # {"Language/Version": "...", ...}
    unresolved: list              # ["file: [NEEDS CLARIFICATION ...]"]
    placeholders: list            # ["file: [FEATURE NAME]"]
    sizes: dict                   # {"spec.md": chars, ...}


def _strip_comments(text):
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def _plain(md):
    return re.sub(r"\*\*|`", "", md).strip()


def _paths(text, task_id):
    quoted = [next(part for part in m.groups() if part is not None).strip() for m in QUOTED_RE.finditer(text)]
    candidates = [part for part in quoted if PATH_END_RE.search(part)]
    candidates.extend(m.group() for m in PATH_RE.finditer(QUOTED_RE.sub(" ", text)))
    files = set()
    for path in candidates:
        if "://" in path:
            continue
        normalized = path.replace("\\", "/")
        parts = normalized.split("/")
        if normalized.startswith(("/", "~")) or ".." in parts or re.search(r'[<>:"|?*\x00-\x1f]', normalized):
            raise SpecParseError(f"{task_id} needs a project-relative file path, got {path!r}")
        files.add("/".join(part for part in parts if part not in ("", ".")))
    return sorted(files)


def parse_tasks(text):
    """Parse a Spec Kit tasks.md into SpecTask objects in document order."""
    tasks, phase, phase_index = [], "Tasks", 0
    lines = _strip_comments(text).splitlines()
    for index, line in enumerate(lines):
        m = PHASE_RE.match(line)
        if m and not line.startswith("###"):
            title = m.group("title")
            if title.lower().startswith(("format", "path conventions", "dependencies", "parallel",
                                         "implementation strategy", "notes")):
                phase = None  # explanatory sections hold examples, not tasks
                continue
            phase_index += 1
            phase = (f"Phase {m.group('num')}: " if m.group("num") else "") + title
            continue
        m = TASK_RE.match(line)
        if not m or phase is None:
            continue
        rest, parallel, story = _item_text(lines, index, m.group("rest")), False, None
        while True:
            t = TAG_RE.match(rest)
            if not t:
                break
            tag = t.group("tag").strip()
            if tag.upper() == "P":
                parallel = True
            elif re.fullmatch(r"US\d+", tag, re.I):
                story = tag.upper()
            else:
                break
            rest = rest[t.end():]
        deps = []
        for d in DEPENDS_RE.finditer(rest):
            deps += re.findall(r"T\d{3,}", d.group("ids"))
        files = _paths(rest, m.group("id"))
        tasks.append(SpecTask(id=m.group("id"), description=_plain(rest), phase=phase, phase_index=phase_index,
                              parallel=parallel, story=story, done=m.group("done") != " ",
                              depends_on=deps, files=files))
    return tasks


def _item_text(lines, index, initial):
    """Read a list item's wrapped body, stopping at a sibling or a new Markdown block."""
    first = lines[index]
    base_indent = len(first.expandtabs(4)) - len(first.lstrip().expandtabs(4))
    content, separated = [initial], False
    for next_index in range(index + 1, len(lines)):
        line = lines[next_index]
        stripped = line.lstrip()
        if not stripped:
            separated = True
            continue
        if stripped.startswith(("#", "```", "~~~")) or any(
            pattern.match(line) for pattern in (REQ_RE, SCENARIO_RE, TASK_RE)
        ):
            break
        indent = len(line.expandtabs(4)) - len(stripped.expandtabs(4))
        if indent <= base_indent and (separated or LIST_ITEM_RE.match(line)):
            break
        content.append(stripped)
        separated = False
    return " ".join(content).strip()


def parse_spec(text):
    lines = _strip_comments(text).splitlines()
    title, reqs, scenarios, stories = None, [], [], []
    for index, line in enumerate(lines):
        if title is None and line.startswith("# "):
            title = re.sub(r"^#\s+(?:Feature Specification:\s*)?", "", line).strip()
        m = REQ_RE.match(line)
        if m:
            reqs.append((m.group("id"), _plain(_item_text(lines, index, m.group("text")))))
        if SCENARIO_RE.match(line):
            initial = re.sub(r"^\s*\d+\.\s*", "", line)
            scenarios.append(_plain(_item_text(lines, index, initial)))
        m = STORY_RE.match(line)
        if m:
            stories.append((int(m.group("n")), m.group("title").strip(), m.group("prio")))
    return title or "Untitled feature", reqs, scenarios, stories


def parse_plan(text):
    text = _strip_comments(text)
    summary, ctx, accept = "", {}, []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip().lower() == "## summary":
            body = []
            for nxt in lines[i + 1:]:
                if nxt.startswith("#"):
                    break
                body.append(nxt.strip())
            summary = _plain(" ".join(x for x in body if x))
        m = re.match(r"^\*\*(?P<k>[^*]+)\*\*:\s*(?P<v>.+)$", line.strip())
        if m:
            ctx[m.group("k").strip()] = _plain(m.group("v"))
        if ACCEPT_HEADING_RE.match(line):
            for next_index in range(i + 1, len(lines)):
                nxt = lines[next_index]
                if nxt.lstrip().startswith("#"):
                    break
                bullet = re.match(r"^\s*[-*]\s*(?=`)", nxt)
                if bullet:
                    item = _item_text(lines, next_index, nxt[bullet.end():])
                    command = re.match(r"`(?P<cmd>[^`]+)`", item)
                    if not command or not command.group("cmd").strip():
                        raise SpecParseError(f"plan.md line {next_index + 1} needs an acceptance command in backticks")
                    accept.append(command.group("cmd").strip())
    return summary, ctx, accept


def read_feature(directory):
    """Read spec.md, plan.md and tasks.md from a Spec Kit feature directory."""
    d = Path(directory)
    texts = {}
    for name in ("spec.md", "plan.md", "tasks.md"):
        p = d / name
        if not p.is_file():
            raise FileNotFoundError(f"{p} not found (a Spec Kit feature directory needs spec.md, plan.md, tasks.md)")
        texts[name] = p.read_text(encoding="utf-8-sig")
    title, reqs, scenarios, stories = parse_spec(texts["spec.md"])
    summary, ctx, accept = parse_plan(texts["plan.md"])
    unresolved, placeholders = [], []
    for name, t in texts.items():
        body = _strip_comments(t)
        unresolved += [f"{name}: {m}" for m in UNRESOLVED_RE.findall(body)]
        placeholders += [f"{name}: {m}" for m in PLACEHOLDER_RE.findall(body)]
    return Feature(title=title, summary=summary, requirements=reqs, scenarios=scenarios, stories=stories,
                   tasks=parse_tasks(texts["tasks.md"]), acceptance=accept, technical_context=ctx,
                   unresolved=unresolved, placeholders=placeholders,
                   sizes={k: len(v) for k, v in texts.items()})
