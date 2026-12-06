"""Content pins for original multi-file tasks, in the form the paired RIEF manifest takes (#22, #78).

For each task in benchmarks/multifile/<id>/ it computes three SHA-256 pins:

- workspace_sha256: the fixture/ tree the agent starts from (TASK.md and the public tests included);
- spec_sha256: fixture/TASK.md;
- evaluator_sha256: hidden_test.py and task.json (the hidden checks and the editable/protected scoring rules).

A tree digest is SHA-256 over the lines `<posix relative path>\\0<sha256 of content>\\n`, sorted by path.
Text is normalised to LF before hashing (the repository stores LF; a Windows checkout may hold CRLF),
so the same commit gives the same pins on every platform. __pycache__ directories and *.pyc files are
ignored. A file digest is the tree digest of that single file, so every pin is computed the same way.

    python -B scripts/Pin-MultiFileTask.py [--task all|<id>] [--json out.json]
    python -B scripts/Pin-MultiFileTask.py --task <id> --verify-workspace <dir>

--verify-workspace checks that a freshly copied workspace still matches the task's fixture pin, before a
run starts. It exits 1 and lists the differing files when it does not.
Pinning does not freeze anything: an independent reviewer records the pins for a study (see #22).
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "benchmarks" / "multifile"
IGNORED_DIRS = {"__pycache__"}
IGNORED_SUFFIXES = {".pyc"}


def content_digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def tree_files(base, paths=None):
    """{posix relative path: content digest}. paths: optional relative paths to include (default: all files)."""
    base = Path(base)
    if paths is None:
        files = [p for p in base.rglob("*") if p.is_file()
                 and not IGNORED_DIRS.intersection(p.relative_to(base).parts[:-1])
                 and p.suffix not in IGNORED_SUFFIXES]
    else:
        files = [base / p for p in paths]
    return {f.relative_to(base).as_posix(): content_digest(f.read_bytes()) for f in files}


def tree_digest(entries):
    lines = "".join(f"{path}\0{digest}\n" for path, digest in sorted(entries.items()))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def task_pins(task):
    task = Path(task)
    meta = json.loads((task / "task.json").read_text(encoding="utf-8"))
    return {
        "task_id": meta["id"], "version": meta.get("version"),
        "workspace_sha256": tree_digest(tree_files(task / "fixture")),
        "spec_sha256": tree_digest(tree_files(task / "fixture", ["TASK.md"])),
        "evaluator_sha256": tree_digest(tree_files(task, ["hidden_test.py", "task.json"])),
    }


def verify_workspace(task, workspace):
    """Sorted list of differences between a workspace and the task fixture; empty when they match."""
    want, got = tree_files(Path(task) / "fixture"), tree_files(workspace)
    diffs = [f"missing {p}" for p in sorted(set(want) - set(got))]
    diffs += [f"extra {p}" for p in sorted(set(got) - set(want))]
    diffs += [f"changed {p}" for p in sorted(set(want) & set(got)) if want[p] != got[p]]
    return diffs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", default="all")
    ap.add_argument("--tasks-dir", type=Path, default=TASKS)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--verify-workspace", type=Path)
    a = ap.parse_args(argv)
    if a.verify_workspace:
        if a.task == "all":
            ap.error("--verify-workspace needs --task <id>")
        diffs = verify_workspace(a.tasks_dir / a.task, a.verify_workspace)
        for d in diffs:
            print(d)
        print("workspace matches the fixture pin" if not diffs else f"workspace differs: {len(diffs)} file(s)")
        return 1 if diffs else 0
    tasks = (sorted(p for p in a.tasks_dir.iterdir() if (p / "task.json").is_file()) if a.task == "all"
             else [a.tasks_dir / a.task])
    pins = [task_pins(t) for t in tasks]
    for p in pins:
        print(f"{p['task_id']} v{p['version']}\n  workspace {p['workspace_sha256']}\n"
              f"  spec      {p['spec_sha256']}\n  evaluator {p['evaluator_sha256']}")
    if a.json:
        a.json.write_text(json.dumps({"schema": "athena.multifile-task-pins.v1", "tasks": pins}, indent=2) + "\n",
                          encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
