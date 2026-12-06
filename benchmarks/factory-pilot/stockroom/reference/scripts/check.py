"""Offline quality gate: syntax check (writes no bytecode), unittest, optional tools only if installed.

Never installs anything and never uses the network. Exit code 0 only when every check that ran passed.
"""
import ast
import importlib.util
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(label, cmd):
    print(f"== {label}: {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, cwd=ROOT).returncode == 0


def main():
    bad = []
    for folder in ("stockroom", "tests", "scripts"):
        for base, _, files in os.walk(os.path.join(ROOT, folder)):
            for name in sorted(f for f in files if f.endswith(".py")):
                path = os.path.join(base, name)
                try:
                    with open(path, encoding="utf-8") as f:
                        ast.parse(f.read(), filename=path)
                except SyntaxError as e:
                    bad.append(f"{path}: {e}")
    ok = not bad
    print("\n".join(bad) or "== syntax: ok", flush=True)
    ok = run("unittest", [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"]) and ok
    optional = []
    if shutil.which("ruff"):
        optional.append(("ruff (optional, installed)", ["ruff", "check", "."]))
    if importlib.util.find_spec("pytest") is not None:
        optional.append(("pytest (optional, installed)", [sys.executable, "-B", "-m", "pytest", "-q", "-p",
                                                          "no:cacheprovider"]))
    for label, cmd in optional:
        ok = run(label, cmd) and ok
    skipped = {"ruff", "pytest"} - {label.split()[0] for label, _ in optional}
    if skipped:
        print(f"== skipped (not installed, not fetched): {', '.join(sorted(skipped))}")
    print("CHECK PASSED" if ok else "CHECK FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
