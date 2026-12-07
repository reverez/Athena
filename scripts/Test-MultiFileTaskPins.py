"""Offline tests for scripts/Pin-MultiFileTask.py (synthetic tasks plus the repository's own tasks)."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import os
import shutil
import subprocess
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


def make_task(base, newline="\n", name="demo"):
    task = base / name
    (task / "fixture" / "pkg").mkdir(parents=True)
    (task / "fixture" / "TASK.md").write_bytes(f"# Demo{newline}Do it.{newline}".encode())
    (task / "fixture" / "pkg" / "a.py").write_bytes(f"X = 1{newline}".encode())
    (task / "fixture" / "test_demo.py").write_bytes(f"import pkg{newline}".encode())
    (task / "hidden_test.py").write_bytes(f"print('1/1 hidden checks passed'){newline}".encode())
    (task / "task.json").write_text(json.dumps({"id": name, "version": 1}), encoding="utf-8")
    return task


with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    lf = pins.task_pins(make_task(td / "lf"))
    crlf = pins.task_pins(make_task(td / "crlf", "\r\n"))
    check("pins are 64-hex sha256 (the #78 manifest pattern)",
          all(SHA.fullmatch(lf[k]) for k in ("workspace_sha256", "spec_sha256", "evaluator_sha256")))
    check("CRLF and LF checkouts give the same canonical pins", all(lf[k] == crlf[k] for k in pins.PIN_KEYS))
    check("the three pins differ", len({lf["workspace_sha256"], lf["spec_sha256"], lf["evaluator_sha256"]}) == 3)
    check("task id and version reported", lf["task_id"] == "demo" and lf["version"] == 1)

    check("raw byte pins differ between CRLF and LF checkouts", lf["workspace_bytes_sha256"] != crlf["workspace_bytes_sha256"])

    task = td / "lf" / "demo"

    def refused(fn, *args, contains=""):
        try:
            fn(*args)
        except pins.PinError as e:
            return contains in str(e)
        return False

    # executable caches are refused, not skipped
    (task / "fixture" / "pkg" / "__pycache__").mkdir()
    (task / "fixture" / "pkg" / "__pycache__" / "a.cpython-312.pyc").write_bytes(b"\0junk")
    check("a __pycache__ directory is refused", refused(pins.task_pins, task, contains="executable cache"))
    shutil.rmtree(task / "fixture" / "pkg" / "__pycache__")
    (task / "fixture" / "stray.pyc").write_bytes(b"\0junk")
    check("a stray .pyc is refused", refused(pins.task_pins, task, contains="executable cache"))
    (task / "fixture" / "stray.pyc").unlink()

    # binary content is refused (NUL byte or invalid UTF-8)
    (task / "fixture" / "blob.dat").write_bytes(b"ab\0cd")
    check("a NUL byte is refused", refused(pins.task_pins, task, contains="NUL"))
    (task / "fixture" / "blob.dat").write_bytes(b"caf\xe9\r\n")
    check("invalid UTF-8 is refused", refused(pins.task_pins, task, contains="not UTF-8"))
    (task / "fixture" / "blob.dat").unlink()
    check("canonical form only rewrites CRLF", pins.canonical(b"a\r\nb\rc\n") == b"a\nb\rc\n")

    # links and reparse points are refused: a directory junction needs no privilege on Windows
    if os.name == "nt":
        target = td / "outside"
        target.mkdir()
        (target / "x.py").write_bytes(b"X = 9\n")
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(task / "fixture" / "linked"), str(target)],
                              capture_output=True).returncode == 0
        check("a junction is refused", made and refused(pins.task_pins, task, contains="reparse"))
        if made:
            os.rmdir(task / "fixture" / "linked")
    try:
        os.symlink(task / "fixture" / "pkg" / "a.py", task / "fixture" / "alias.py")
        check("a file symlink is refused", refused(pins.task_pins, task, contains="link"))
        (task / "fixture" / "alias.py").unlink()
    except (OSError, NotImplementedError):
        print("SKIP file symlink check (no symlink privilege here)")
    check("the tree pins again once cleaned", pins.task_pins(task) == lf)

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

    # frozen pins: record them, then check drift against the frozen file, not the current fixture
    frozen_path = td / "frozen.json"
    with contextlib.redirect_stdout(io.StringIO()):
        code = pins.main(["--tasks-dir", str(td / "lf"), "--json", str(frozen_path)])
    data = json.loads(frozen_path.read_text(encoding="utf-8"))
    check("--json writes every task's pins", code == 0 and data["tasks"] == [pins.task_pins(task)]
          and data["schema"] == pins.SCHEMA)
    frozen = pins.load_frozen(frozen_path)
    check("current task matches its frozen pins", pins.check_pins(task, frozen) == [])

    ws = td / "ws"
    shutil.copytree(task / "fixture", ws)
    check("a fresh copy verifies against the frozen pin", pins.verify_workspace(task, ws, frozen) == [])

    # drift on the workspace side
    (ws / "pkg" / "a.py").write_bytes(b"X = 3\n")
    got = pins.verify_workspace(task, ws, frozen)
    check("workspace drift is caught", len(got) == 1 and got[0].startswith("workspace differs"))
    (ws / "pkg" / "a.py").write_bytes(b"X = 1\n")

    # drift on the fixture side: the fixture and the workspace change together, so a comparison with the
    # current fixture would pass; the frozen pin catches both
    for d in (task / "fixture", ws):
        (d / "pkg" / "a.py").write_bytes(b"X = 4\n")
    check("the current-fixture diagnostic would pass", pins.diff_fixture(task, ws) == [])
    got = pins.verify_workspace(task, ws, frozen)
    check("joint drift of fixture and workspace is caught by the frozen pin",
          any(g.startswith("workspace differs") for g in got) and any(g.startswith("fixture drifted") for g in got))
    drift = pins.check_pins(task, frozen)
    check("check_pins reports only the drifted workspace pin", len(drift) == 1 and "workspace_sha256 drifted" in drift[0])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = pins.main(["--tasks-dir", str(td / "lf"), "--check-pins", str(frozen_path)])
    check("--check-pins exits 1 on drift", code == 1 and "workspace_sha256 drifted" in buf.getvalue())
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = pins.main(["--tasks-dir", str(td / "lf"), "--task", "demo", "--verify-workspace", str(ws),
                          "--pins", str(frozen_path)])
    check("--verify-workspace exits 1 on drift", code == 1 and "verification failed: 2" in buf.getvalue())
    (task / "fixture" / "pkg" / "a.py").write_bytes(b"X = 1\n")
    (ws / "pkg" / "a.py").write_bytes(b"X = 1\n")

    # a cache in the copied workspace is a refusal, not a silent match
    (ws / "pkg" / "__pycache__").mkdir()
    got = pins.verify_workspace(task, ws, frozen)
    check("a cache in the workspace is refused", len(got) == 1 and "workspace refused: executable cache" in got[0])
    shutil.rmtree(ws / "pkg" / "__pycache__")

    try:
        pins.main(["--tasks-dir", str(td / "lf"), "--task", "demo", "--verify-workspace", str(ws)])
        needs_pins = False
    except SystemExit:
        needs_pins = True
    check("--verify-workspace without frozen pins is refused", needs_pins)

    bad = td / "bad.json"
    bad.write_text(json.dumps({"schema": pins.SCHEMA, "tasks": [{"task_id": "demo", "workspace_sha256": "x",
                                                                    "spec_sha256": "y", "evaluator_sha256": "z"}]}),
                   encoding="utf-8")
    check("a frozen file without 64-hex pins is refused", refused(pins.load_frozen, bad, contains="64-hex"))

    # the current-fixture diagnostic lists files and says it is not verification
    (ws / "pkg" / "a.py").write_bytes(b"X = 3\n")
    (ws / "notes.txt").write_bytes(b"hi\n")
    (ws / "test_demo.py").unlink()
    check("diff-fixture lists changed, extra and missing files",
          pins.diff_fixture(task, ws) == ["missing test_demo.py", "extra notes.txt", "changed pkg/a.py"])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = pins.main(["--tasks-dir", str(td / "lf"), "--task", "demo", "--diff-fixture", str(ws)])
    check("--diff-fixture is labelled a diagnostic", code == 1 and "DIAGNOSTIC" in buf.getvalue()
          and "not a frozen pin" in buf.getvalue())

# second review: the frozen task set must match exactly, and the pin file and task ids must be well formed
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    root = td / "tasks"
    for name in ("alpha", "beta", "gamma"):
        t = make_task(root, name=name)
    frozen_path = td / "frozen.json"
    with contextlib.redirect_stdout(io.StringIO()):
        pins.main(["--tasks-dir", str(root), "--json", str(frozen_path)])

    def run(*args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = pins.main(["--tasks-dir", str(root), *args])
        return code, buf.getvalue()

    check("the full frozen set checks clean", run("--check-pins", str(frozen_path))[0] == 0)
    shutil.rmtree(root / "beta")
    shutil.rmtree(root / "gamma")
    code, out = run("--check-pins", str(frozen_path))
    check("frozen tasks deleted from disk fail the full-set check", code == 1 and "beta: frozen but missing on disk" in out
          and "gamma: frozen but missing on disk" in out)
    shutil.rmtree(root / "alpha")
    code, out = run("--check-pins", str(frozen_path))
    check("an empty task directory never reports a match", code == 1 and "all pins match" not in out)
    for name in ("alpha", "beta", "gamma", "delta"):
        make_task(root, name=name)
    code, out = run("--check-pins", str(frozen_path))
    check("an unfrozen task on disk fails the full-set check", code == 1 and "delta: on disk but not frozen" in out)
    shutil.rmtree(root / "delta")
    check("a single-task check needs only that task", run("--task", "alpha", "--check-pins", str(frozen_path))[0] == 0)

    data = json.loads(frozen_path.read_text(encoding="utf-8"))

    def frozen_variant(tasks):
        f = td / "variant.json"
        f.write_text(json.dumps(dict(data, tasks=tasks)), encoding="utf-8")
        return f

    def refused_file(tasks, text):
        try:
            pins.load_frozen(frozen_variant(tasks))
        except pins.PinError as e:
            return text in str(e)
        return False

    check("a pin file with no tasks is refused", refused_file([], "no tasks"))
    check("a duplicate task id is refused", refused_file(data["tasks"] + [data["tasks"][0]], "duplicate task_id"))
    check("an empty task id is refused", refused_file([dict(data["tasks"][0], task_id="")], "empty or missing"))

    (root / "alpha" / "task.json").write_text(json.dumps({"id": "beta", "version": 1}), encoding="utf-8")
    code, out = run("--task", "alpha", "--check-pins", str(frozen_path))
    check("a task id that does not name its directory is refused", code == 2 and "does not match its directory" in out)
    (root / "alpha" / "task.json").write_text(json.dumps({"id": "alpha", "version": 1}), encoding="utf-8")
    code, out = run("--task", "../alpha", "--check-pins", str(frozen_path))
    check("a task argument that is a path is refused", code == 2 and "no task" in out)

    # case-insensitive cache names (Windows paths are case-insensitive)
    (root / "alpha" / "fixture" / "pkg" / "__PyCache__").mkdir()
    check("a cache directory in another case is refused", run("--task", "alpha")[0] == 2)
    os.rmdir(root / "alpha" / "fixture" / "pkg" / "__PyCache__")
    (root / "alpha" / "fixture" / "Stray.PYC").write_bytes(b"x\n")
    check("a .PYC file is refused", run("--task", "alpha")[0] == 2)
    (root / "alpha" / "fixture" / "Stray.PYC").unlink()

    # links on the way to a file are refused before anything is read
    if os.name == "nt":
        def junction(link, target):
            return subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                                  capture_output=True).returncode == 0

        elsewhere = td / "elsewhere"
        shutil.copytree(root / "beta", elsewhere / "beta")
        shutil.rmtree(root / "beta")
        made = junction(root / "beta", elsewhere / "beta")
        code, out = run("--task", "beta", "--check-pins", str(frozen_path))
        check("a linked task root is refused", made and code == 2 and "reparse" in out)
        os.rmdir(root / "beta")
        shutil.move(str(elsewhere / "beta"), str(root / "beta"))
        made = junction(td / "linked-tasks", root)
        with contextlib.redirect_stdout(io.StringIO()):
            code = pins.main(["--tasks-dir", str(td / "linked-tasks"), "--task", "alpha"])
        check("a linked tasks directory is refused", made and code == 2)
        os.rmdir(td / "linked-tasks")
        shutil.move(str(root / "gamma" / "fixture"), str(td / "gamma-fixture"))
        made = junction(root / "gamma" / "fixture", td / "gamma-fixture")
        try:
            pins.tree_files(root / "gamma" / "fixture", ["TASK.md"])
            spec_refused = False
        except pins.PinError:
            spec_refused = True
        check("an explicit file under a linked fixture is refused", made and spec_refused)
        os.rmdir(root / "gamma" / "fixture")
    check("the task set checks clean again", os.name != "nt" or run("--task", "alpha", "--check-pins", str(frozen_path))[0] == 0)

# the repository's own tasks pin cleanly and each fixture verifies against itself
real = sorted(p for p in pins.TASKS.iterdir() if (p / "task.json").is_file())
real_pins = [pins.task_pins(t) for t in real]
check("every repository task pins", len(real_pins) == len(real) > 0
      and all(SHA.fullmatch(p["workspace_sha256"]) for p in real_pins))
check("repository task pins are unique", len({p["workspace_sha256"] for p in real_pins}) == len(real_pins))
check("every repository fixture matches its own pins", all(pins.check_pins(t, {p['task_id']: p for p in real_pins}) == []
                                                           for t in real))

for note in failed:
    print("FAIL", note)
print(f"{passed}/{passed + len(failed)} pin checks passed")
sys.exit(1 if failed else 0)
