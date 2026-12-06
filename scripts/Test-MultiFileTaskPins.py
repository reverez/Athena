"""Offline tests for scripts/Pin-MultiFileTask.py (synthetic tasks plus the repository's own tasks)."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pins", ROOT / "scripts" / "Pin-MultiFileTask.py")
pins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pins)

passed, failed = 0, []
SHA = re.compile(r"[0-9a-f]{64}")


def check(note, cond):
    global passed
    if cond:
        passed += 1
    else:
        failed.append(note)


def make_task(base, newline="\n"):
    task = base / "demo"
    (task / "fixture" / "pkg").mkdir(parents=True)
    (task / "fixture" / "TASK.md").write_bytes(f"# Demo{newline}Do it.{newline}".encode())
    (task / "fixture" / "pkg" / "a.py").write_bytes(f"X = 1{newline}".encode())
    (task / "fixture" / "test_demo.py").write_bytes(f"import pkg{newline}".encode())
    (task / "hidden_test.py").write_bytes(f"print('1/1 hidden checks passed'){newline}".encode())
    (task / "task.json").write_text(json.dumps({"id": "demo", "version": 1}), encoding="utf-8")
    return task


with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    lf = pins.task_pins(make_task(td / "lf"))
    crlf = pins.task_pins(make_task(td / "crlf", "\r\n"))
    check("pins are 64-hex sha256 (the #78 manifest pattern)",
          all(SHA.fullmatch(lf[k]) for k in ("workspace_sha256", "spec_sha256", "evaluator_sha256")))
    check("CRLF and LF checkouts give the same pins", lf == crlf)
    check("the three pins differ", len({lf["workspace_sha256"], lf["spec_sha256"], lf["evaluator_sha256"]}) == 3)
    check("task id and version reported", lf["task_id"] == "demo" and lf["version"] == 1)

    task = td / "lf" / "demo"
    (task / "fixture" / "pkg" / "__pycache__").mkdir()
    (task / "fixture" / "pkg" / "__pycache__" / "a.cpython-312.pyc").write_bytes(b"\0junk")
    (task / "fixture" / "stray.pyc").write_bytes(b"\0junk")
    check("bytecode caches are ignored", pins.task_pins(task) == lf)

    (task / "fixture" / "pkg" / "a.py").write_bytes(b"X = 2\n")
    changed = pins.task_pins(task)
    check("a fixture edit changes only the workspace pin",
          changed["workspace_sha256"] != lf["workspace_sha256"] and changed["spec_sha256"] == lf["spec_sha256"]
          and changed["evaluator_sha256"] == lf["evaluator_sha256"])
    (task / "fixture" / "pkg" / "a.py").write_bytes(b"X = 1\n")
    (task / "fixture" / "TASK.md").write_bytes(b"# Demo\nDo it now.\n")
    changed = pins.task_pins(task)
    check("a spec edit changes the spec and workspace pins",
          changed["spec_sha256"] != lf["spec_sha256"] and changed["workspace_sha256"] != lf["workspace_sha256"])
    (task / "fixture" / "TASK.md").write_bytes(b"# Demo\nDo it.\n")
    (task / "task.json").write_text(json.dumps({"id": "demo", "version": 1, "protected": ["x"]}), encoding="utf-8")
    changed = pins.task_pins(task)
    check("a scoring-rule edit changes the evaluator pin only",
          changed["evaluator_sha256"] != lf["evaluator_sha256"] and changed["workspace_sha256"] == lf["workspace_sha256"])
    (task / "task.json").write_text(json.dumps({"id": "demo", "version": 1}), encoding="utf-8")
    check("restoring the files restores the pins", pins.task_pins(task) == lf)

    a, b = td / "ra", td / "rb"
    for d, name in ((a, "one.py"), (b, "two.py")):
        d.mkdir()
        (d / name).write_bytes(b"same\n")
    check("a rename changes the tree digest", pins.tree_digest(pins.tree_files(a)) != pins.tree_digest(pins.tree_files(b)))

    ws = td / "ws"
    shutil.copytree(task / "fixture", ws)
    check("a fresh copy verifies", pins.verify_workspace(task, ws) == [])
    (ws / "pkg" / "a.py").write_bytes(b"X = 3\n")
    (ws / "notes.txt").write_bytes(b"hi\n")
    (ws / "test_demo.py").unlink()
    check("verify lists changed, extra and missing files",
          pins.verify_workspace(task, ws) == ["missing test_demo.py", "extra notes.txt", "changed pkg/a.py"])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = pins.main(["--tasks-dir", str(td / "lf"), "--task", "demo", "--verify-workspace", str(ws)])
    check("--verify-workspace exits 1 on a mismatch", code == 1 and "differs: 3 file(s)" in buf.getvalue())

    out = td / "pins.json"
    with contextlib.redirect_stdout(io.StringIO()):
        code = pins.main(["--tasks-dir", str(td / "lf"), "--json", str(out)])
    data = json.loads(out.read_text(encoding="utf-8"))
    check("--json writes every task's pins", code == 0 and data["tasks"] == [pins.task_pins(task)])

# the repository's own tasks pin cleanly and each fixture verifies against itself
real = sorted(p for p in pins.TASKS.iterdir() if (p / "task.json").is_file())
real_pins = [pins.task_pins(t) for t in real]
check("every repository task pins", len(real_pins) == len(real) > 0
      and all(SHA.fullmatch(p["workspace_sha256"]) for p in real_pins))
check("repository task pins are unique", len({p["workspace_sha256"] for p in real_pins}) == len(real_pins))
check("every repository fixture verifies against itself", all(pins.verify_workspace(t, t / "fixture") == [] for t in real))

for note in failed:
    print("FAIL", note)
print(f"{passed}/{passed + len(failed)} pin checks passed")
sys.exit(1 if failed else 0)
