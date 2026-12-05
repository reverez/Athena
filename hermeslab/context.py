"""Deterministic context collection, local retrieval and patch delivery (no model involved)."""
import collections
import difflib
import json
import math
import re
from pathlib import Path

TEXT_EXT = {".py", ".md", ".txt", ".rst", ".json", ".toml", ".yaml", ".yml", ".ini", ".cfg", ".js", ".ts", ".tsx",
            ".jsx", ".css", ".html", ".ps1", ".sh", ".bat", ".c", ".h", ".cpp", ".hpp", ".rs", ".go", ".java", ".cs",
            ".sql", ".csv", ".xml"}
HIDDEN = ".hermeslab"


def files(root: Path):
    for p in sorted(root.rglob("*")):
        if p.is_file() and HIDDEN not in p.relative_to(root).parts and "__pycache__" not in p.parts:
            yield p


def is_text(p: Path):
    if p.suffix.lower() in TEXT_EXT or p.name in ("README", "LICENSE", "Makefile", "Dockerfile"):
        try:
            p.read_bytes()[:2048].decode("utf-8")
            return True
        except (UnicodeDecodeError, OSError):
            return False
    return False


def detect_tests(root: Path):
    hints = []
    if list(root.glob("test_*.py")) or list(root.glob("tests/test_*.py")) or (root / "tests").is_dir():
        hints.append("python -B -m unittest -v   (or pytest if the project uses it)")
    if (root / "package.json").is_file():
        try:
            if "test" in json.loads((root / "package.json").read_text(encoding="utf-8")).get("scripts", {}):
                hints.append("npm test")
        except (ValueError, OSError):
            pass
    if (root / "Cargo.toml").is_file():
        hints.append("cargo test")
    return hints


def collect(root: Path, objective: str, max_tree=300, contents_chars=30000):
    all_files = list(files(root))
    by_ext = collections.Counter(p.suffix.lower() or "(none)" for p in all_files)
    lines = [f"# Context for: {objective}", "", f"{len(all_files)} files. By extension: "
             + ", ".join(f"{k} {v}" for k, v in by_ext.most_common(12)), "", "## Files"]
    for p in all_files[:max_tree]:
        lines.append(f"- {p.relative_to(root).as_posix()} ({p.stat().st_size} B)")
    if len(all_files) > max_tree:
        lines.append(f"- ... {len(all_files) - max_tree} more")
    for name in ("README.md", "README.rst", "README.txt", "README", "TASK.md"):
        p = root / name
        if p.is_file():
            head = p.read_text(encoding="utf-8", errors="replace").splitlines()[:80]
            lines += ["", f"## {name} (first {len(head)} lines)", *head]
    tests = detect_tests(root)
    lines += ["", "## Test commands detected", *(f"- {t}" for t in tests or ["none detected"])]
    included, omitted, used = [], [], 0
    if contents_chars:
        lines += ["", f"## File contents (text files, smallest first, up to {contents_chars} characters)"]
        for p in sorted((p for p in all_files if is_text(p)), key=lambda p: p.stat().st_size):
            rel = p.relative_to(root).as_posix()
            if rel.startswith(("README", "TASK.md")):
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            if used + len(text) > contents_chars:
                omitted.append(rel)
                continue
            lines += ["", f"### {rel}", "```", text.rstrip(), "```"]
            included.append(rel)
            used += len(text)
        if omitted:
            lines += ["", "Not included (budget): " + ", ".join(omitted[:50])]
    return "\n".join(lines), {"files": len(all_files), "tests": tests, "contents_included": len(included),
                              "contents_omitted": len(omitted)}


def chunks(root: Path, size=1200):
    for p in files(root):
        if not is_text(p) or p.stat().st_size > 2 * 2**20:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for i in range(0, len(text), size):
            yield p.relative_to(root).as_posix(), i // size, text[i:i + size]


def retrieve(root: Path, query: str, k=12, budget_chars=20000):
    """BM25-style keyword retrieval over workspace text files. Deterministic and local."""
    terms = [t for t in re.findall(r"[a-z0-9_]{3,}", query.lower())]
    docs = list(chunks(root))
    if not docs or not terms:
        return []
    toks = [collections.Counter(re.findall(r"[a-z0-9_]{3,}", d[2].lower())) for d in docs]
    n = len(docs)
    avg = sum(sum(t.values()) for t in toks) / n
    df = {t: sum(1 for c in toks if t in c) for t in set(terms)}
    scored = []
    for (path, idx, text), c in zip(docs, toks):
        length = sum(c.values()) or 1
        s = 0.0
        for t in terms:
            if c[t]:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * c[t] * 2.2 / (c[t] + 1.2 * (0.25 + 0.75 * length / avg))
        if s > 0:
            scored.append((s, path, idx, text))
    scored.sort(key=lambda x: -x[0])
    out, used = [], 0
    for s, path, idx, text in scored[:k]:
        if used + len(text) > budget_chars:
            break
        out.append({"path": path, "chunk": idx, "score": round(s, 3), "text": text})
        used += len(text)
    return out


def diff(baseline: Path, workspace: Path):
    """Unified diff of text files plus a list of binary/added/removed files, excluding .hermeslab."""
    before = {p.relative_to(baseline).as_posix(): p for p in files(baseline)}
    after = {p.relative_to(workspace).as_posix(): p for p in files(workspace)}
    patch, changed = [], []
    for rel in sorted(set(before) | set(after)):
        a, b = before.get(rel), after.get(rel)
        if a and b and a.read_bytes() == b.read_bytes():
            continue
        status = "added" if not a else "removed" if not b else "modified"
        changed.append({"path": rel, "status": status})
        try:
            old = a.read_text(encoding="utf-8").splitlines(keepends=True) if a else []
            new = b.read_text(encoding="utf-8").splitlines(keepends=True) if b else []
        except UnicodeDecodeError:
            changed[-1]["binary"] = True
            continue
        patch.extend(difflib.unified_diff(old, new, f"a/{rel}" if a else "/dev/null", f"b/{rel}" if b else "/dev/null"))
    return "".join(patch), changed
