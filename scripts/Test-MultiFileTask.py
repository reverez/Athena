"""Validate original multi-file benchmark tasks without any model.

Checks per task: task.json has the fields the runner needs; the fixture starts red on public tests and
hidden checks; the reference overlay passes both with the declared number of hidden checks; every
mutant in reference-mutants/<name>/ (a plausible partial fix, overlaid on the reference) passes the
public tests and fails the hidden checks, so the hidden checks are what catch it; every protected file
exists in the fixture. --task all validates every task directory.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "benchmarks" / "multifile"


def run(cwd, command):
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=60)


def build(task, overlays, dest):
    shutil.copytree(task / "fixture", dest)
    for overlay in overlays:
        shutil.copytree(overlay, dest, dirs_exist_ok=True)


def validate(task):
    print(f"== {task.name}")
    meta = json.loads((task / "task.json").read_text(encoding="utf-8"))
    ok = all(k in meta for k in ("package", "public_test_file", "editable", "protected", "hidden_checks", "max_turns"))
    ok &= meta["id"] == task.name and (task / "fixture" / meta["public_test_file"]).is_file()
    ok &= not (task / "fixture" / "hidden_test.py").exists()
    missing = [p for p in meta.get("protected", []) if not (task / "fixture" / p).is_file()]
    if missing:
        print(f"protected files missing from the fixture: {missing}")
        ok = False
    hidden = (task / "hidden_test.py").read_text(encoding="utf-8")
    public_cmd = [sys.executable, "-B", "-m", "unittest", "-q"]
    hidden_cmd = [sys.executable, "-B", "-c", hidden]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        start = td / "start"
        build(task, [], start)
        pub, hid = run(start, public_cmd), run(start, hidden_cmd)
        print(f"fixture: public exit {pub.returncode}, hidden exit {hid.returncode} (both must be non-zero)")
        ok &= pub.returncode != 0 and hid.returncode != 0
        ref = td / "ref"
        build(task, [task / "reference"], ref)
        pub, hid = run(ref, public_cmd), run(ref, hidden_cmd)
        m = re.search(r"(\d+)/(\d+) hidden checks passed", hid.stdout)
        print(f"reference: public exit {pub.returncode}, hidden exit {hid.returncode} :: "
              f"{hid.stdout.strip() or hid.stderr.strip()[-300:]}")
        ok &= pub.returncode == 0 and hid.returncode == 0 and bool(m) and int(m.group(2)) == meta["hidden_checks"]
        mutants = sorted((task / "reference-mutants").glob("*")) if (task / "reference-mutants").is_dir() else []
        for mutant in mutants:
            dest = td / ("m-" + mutant.name)
            build(task, [task / "reference", mutant], dest)
            pub, hid = run(dest, public_cmd), run(dest, hidden_cmd)
            caught = hid.returncode != 0
            print(f"mutant {mutant.name}: public exit {pub.returncode}, hidden {'caught' if caught else 'MISSED'}"
                  + ("" if pub.returncode == 0 else "  (INVALID: a mutant must pass the public tests)"))
            ok &= caught and pub.returncode == 0
    print("TASK VALID" if ok else "TASK INVALID")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", default="all")
    a = ap.parse_args()
    tasks = sorted(p for p in TASKS.iterdir() if (p / "task.json").is_file()) if a.task == "all" else [TASKS / a.task]
    results = [validate(t) for t in tasks]
    print(f"\n{sum(results)}/{len(results)} tasks valid")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
