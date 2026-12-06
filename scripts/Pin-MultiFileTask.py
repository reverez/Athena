"""Content pins for original multi-file tasks, in the form the paired RIEF manifest takes (#22, #78).

For each task in benchmarks/multifile/<id>/ it computes three SHA-256 pins:

- workspace_sha256: the fixture/ tree the agent starts from (TASK.md and the public tests included);
- spec_sha256: fixture/TASK.md;
- evaluator_sha256: hidden_test.py and task.json only (the hidden checks and the editable/protected scoring
  rules). It does not cover the runner, the scoring harness, the command line, the Python environment or
  the model; a study manifest pins those separately.

Text identity, not byte identity. A pinned tree may hold only regular UTF-8 text files: a symbolic link,
junction or other reparse point, a non-regular file, a file with a NUL byte or invalid UTF-8, a
__pycache__ directory or a *.pyc file is refused (PinError), never skipped. The canonical form of a file
is its bytes with every CRLF replaced by LF, so a Windows checkout (CRLF) and the repository (LF) give the
same pins. Those canonical pins identify the text a task means; they are not the exact bytes a run reads.
pins also reports workspace_bytes_sha256 over the raw bytes, which differs between checkouts and is for
recording what one machine consumed.

A tree digest is SHA-256 over the lines `<posix relative path>\\0<sha256 of content>\\n`, sorted by path.
A file pin is the tree digest of that single file.

    python -B scripts/Pin-MultiFileTask.py [--task all|<id>] [--json out.json]
    python -B scripts/Pin-MultiFileTask.py --check-pins FROZEN.json [--task all|<id>]
    python -B scripts/Pin-MultiFileTask.py --task <id> --verify-workspace <dir> --pins FROZEN.json
    python -B scripts/Pin-MultiFileTask.py --task <id> --diff-fixture <dir>

--check-pins compares the current task files with a frozen pin file recorded earlier (for a study, by an
independent reviewer; see #22). With --task all the task set must match exactly: a frozen task missing on
disk or an unfrozen task on disk fails. A pin file with no tasks, an empty task id or a duplicate id is
refused, and each task id must name its directory. Links are refused on the path to each file read. --verify-workspace checks a copied workspace against the frozen
workspace pin, and also reports whether the current fixture has drifted from it; both must match.
--diff-fixture lists file differences between a directory and the *current* fixture: a diagnostic only,
never study verification, because the fixture itself may have changed. Computing pins freezes nothing.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "benchmarks" / "multifile"
SCHEMA = "athena.multifile-task-pins.v2"
PIN_KEYS = ("workspace_sha256", "spec_sha256", "evaluator_sha256")
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class PinError(ValueError):
    """A tree holds something a text pin cannot identify."""


def _is_link(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & REPARSE)


def canonical(data, name="file"):
    """The canonical text bytes of a file: UTF-8 without NUL, CRLF -> LF. Raises PinError for binary content."""
    if b"\0" in data:
        raise PinError(f"binary content (NUL byte): {name}")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise PinError(f"binary content (not UTF-8): {name}") from None
    return data.replace(b"\r\n", b"\n")


def content_digest(data, name="file"):
    return hashlib.sha256(canonical(data, name)).hexdigest()


def _check_entry(path, rel):
    st = os.lstat(path)
    if _is_link(st):
        raise PinError(f"link or reparse point: {rel}")
    if path.name.lower() == "__pycache__" or path.suffix.lower() == ".pyc":  # case-insensitive on Windows
        raise PinError(f"executable cache: {rel} (remove it; run Python with -B)")
    if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
        raise PinError(f"not a regular file: {rel}")
    return stat.S_ISDIR(st.st_mode)


def no_links(root, rel=""):
    """Refuse a link or reparse point at root or at any component of rel below it, before anything is read."""
    path = Path(root)
    if _is_link(os.lstat(path)):
        raise PinError(f"link or reparse point: {path}")
    for part in Path(rel).parts:
        path = path / part
        if _is_link(os.lstat(path)):
            raise PinError(f"link or reparse point: {path}")


def walk(base):
    """Sorted posix relative paths of every file under base, refusing anything a text pin cannot identify."""
    base = Path(base)
    if _is_link(os.lstat(base)):
        raise PinError(f"link or reparse point: {base}")
    out, stack = [], [base]
    while stack:
        d = stack.pop()
        for entry in sorted(d.iterdir()):
            rel = entry.relative_to(base).as_posix()
            if _check_entry(entry, rel):
                stack.append(entry)
            else:
                out.append(rel)
    return sorted(out)


def tree_files(base, paths=None, raw=False):
    """{posix relative path: digest}. paths: relative paths to include (default: the whole checked tree)."""
    base = Path(base)
    if paths is None:
        paths = walk(base)
    else:
        for rel in paths:
            no_links(base, rel)
            if _check_entry(base / rel, rel):
                raise PinError(f"not a regular file: {rel}")
    out = {}
    for rel in paths:
        data = (base / rel).read_bytes()
        out[rel] = hashlib.sha256(data).hexdigest() if raw else content_digest(data, rel)
        if raw:
            canonical(data, rel)  # the raw digest still refuses binary content
    return out


def tree_digest(entries):
    lines = "".join(f"{path}\0{digest}\n" for path, digest in sorted(entries.items()))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def task_meta(task, tasks_root=None):
    """task.json of a task directory, after refusing links on the way from tasks_root (default: its parent)
    and checking that the task id names its directory."""
    task = Path(task)
    no_links(tasks_root or task.parent, task.relative_to(tasks_root or task.parent))
    no_links(task, "task.json")
    meta = json.loads(canonical((task / "task.json").read_bytes(), "task.json").decode("utf-8"))
    if not isinstance(meta, dict) or meta.get("id") != task.name:
        raise PinError(f"task id {meta.get('id') if isinstance(meta, dict) else None!r} does not match "
                       f"its directory {task.name!r}")
    return meta


def task_pins(task, tasks_root=None):
    task = Path(task)
    meta = task_meta(task, tasks_root)
    return {
        "task_id": meta["id"], "version": meta.get("version"),
        "workspace_sha256": tree_digest(tree_files(task / "fixture")),
        "spec_sha256": tree_digest(tree_files(task / "fixture", ["TASK.md"])),
        "evaluator_sha256": tree_digest(tree_files(task, ["hidden_test.py", "task.json"])),
        "workspace_bytes_sha256": tree_digest(tree_files(task / "fixture", raw=True)),
    }


def load_frozen(path):
    """{task_id: pins} from a frozen pin file; refuses a file without 64-hex pins."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") not in ("athena.multifile-task-pins.v1", SCHEMA):
        raise PinError(f"unknown pin file schema: {data.get('schema')!r}")
    tasks = data.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise PinError("the pin file lists no tasks")
    out = {}
    for t in tasks:
        tid = t.get("task_id") if isinstance(t, dict) else None
        if not isinstance(tid, str) or not tid:
            raise PinError("a pinned task has an empty or missing task_id")
        if tid in out:
            raise PinError(f"duplicate task_id in the pin file: {tid}")
        for k in PIN_KEYS:
            v = t.get(k)
            if not (isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)):
                raise PinError(f"{t.get('task_id')}: {k} is not a 64-hex SHA-256")
        out[t["task_id"]] = t
    return out


def check_task_set(task_dirs, frozen):
    """Full-set mode: the current task ids must equal the frozen ids exactly."""
    current = [Path(t).name for t in task_dirs]
    problems = [f"{tid}: frozen but missing on disk" for tid in sorted(set(frozen) - set(current))]
    problems += [f"{tid}: on disk but not frozen" for tid in sorted(set(current) - set(frozen))]
    return problems


def check_pins(task, frozen):
    """Differences between a task's current pins and its frozen pins; empty when all three match."""
    now = task_pins(task)
    want = frozen.get(now["task_id"])
    if want is None:
        return [f"{now['task_id']}: no frozen pins"]
    return [f"{now['task_id']}: {k} drifted (frozen {want[k][:12]}, now {now[k][:12]})" for k in PIN_KEYS
            if now[k] != want[k]]


def verify_workspace(task, workspace, frozen):
    """Problems with a copied workspace, checked against the frozen workspace pin, not the current fixture.

    Both sides are checked: the workspace must match the frozen pin, and so must the current fixture
    (otherwise the task changed since it was frozen). Returns an empty list when both match."""
    task_id = task_meta(task)["id"]
    want = frozen.get(task_id)
    if want is None:
        return [f"{task_id}: no frozen pins"]
    problems = []
    try:
        got = tree_digest(tree_files(workspace))
        if got != want["workspace_sha256"]:
            problems.append(f"workspace differs from the frozen pin (frozen {want['workspace_sha256'][:12]}, "
                            f"workspace {got[:12]})")
    except PinError as e:
        problems.append(f"workspace refused: {e}")
    try:
        fixture = tree_digest(tree_files(Path(task) / "fixture"))
        if fixture != want["workspace_sha256"]:
            problems.append(f"fixture drifted from the frozen pin (frozen {want['workspace_sha256'][:12]}, "
                            f"fixture {fixture[:12]})")
    except PinError as e:
        problems.append(f"fixture refused: {e}")
    return problems


def diff_fixture(task, workspace):
    """Diagnostic only: file differences between a directory and the CURRENT fixture (not a frozen pin)."""
    want, got = tree_files(Path(task) / "fixture"), tree_files(workspace)
    diffs = [f"missing {p}" for p in sorted(set(want) - set(got))]
    diffs += [f"extra {p}" for p in sorted(set(got) - set(want))]
    diffs += [f"changed {p}" for p in sorted(set(want) & set(got)) if want[p] != got[p]]
    return diffs


def _tasks(a):
    no_links(a.tasks_dir)
    if a.task == "all":
        return sorted(p for p in a.tasks_dir.iterdir() if (p / "task.json").is_file())
    task = a.tasks_dir / a.task
    if Path(a.task).name != a.task or not (task / "task.json").is_file():
        raise PinError(f"no task {a.task!r} in {a.tasks_dir}")
    return [task]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", default="all")
    ap.add_argument("--tasks-dir", type=Path, default=TASKS)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--pins", type=Path, help="a frozen pin file (for --verify-workspace)")
    ap.add_argument("--check-pins", type=Path, metavar="FROZEN", help="compare current task pins with a frozen pin file")
    ap.add_argument("--verify-workspace", type=Path)
    ap.add_argument("--diff-fixture", type=Path, help="diagnostic: differences from the current fixture")
    a = ap.parse_args(argv)
    try:
        if a.verify_workspace:
            if a.task == "all" or not a.pins:
                ap.error("--verify-workspace needs --task <id> and --pins FROZEN.json")
            problems = verify_workspace(_tasks(a)[0], a.verify_workspace, load_frozen(a.pins))
            for p in problems:
                print(p)
            print("workspace and fixture match the frozen pin" if not problems
                  else f"verification failed: {len(problems)} problem(s)")
            return 1 if problems else 0
        if a.diff_fixture:
            if a.task == "all":
                ap.error("--diff-fixture needs --task <id>")
            diffs = diff_fixture(_tasks(a)[0], a.diff_fixture)
            for d in diffs:
                print(d)
            print("DIAGNOSTIC against the current fixture, not a frozen pin: "
                  + ("no differences" if not diffs else f"{len(diffs)} file(s) differ"))
            return 1 if diffs else 0
        if a.check_pins:
            frozen = load_frozen(a.check_pins)
            tasks = _tasks(a)
            problems = check_task_set(tasks, frozen) if a.task == "all" else []
            problems += [p for t in tasks for p in check_pins(t, frozen)]
            for p in problems:
                print(p)
            print("all pins match the frozen file" if not problems else f"{len(problems)} pin problem(s)")
            return 1 if problems else 0
        pins = [task_pins(t) for t in _tasks(a)]
    except PinError as e:
        print(f"refused: {e}")
        return 2
    for p in pins:
        print(f"{p['task_id']} v{p['version']}\n  workspace {p['workspace_sha256']}\n"
              f"  spec      {p['spec_sha256']}\n  evaluator {p['evaluator_sha256']}\n"
              f"  bytes     {p['workspace_bytes_sha256']} (this checkout's raw bytes)")
    if a.json:
        a.json.write_text(json.dumps({"schema": SCHEMA, "tasks": pins}, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
