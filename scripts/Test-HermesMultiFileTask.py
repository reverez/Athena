"""Run one original multi-file benchmark task (benchmarks/multifile/<task>) through the full Hermes agent.

Same isolation as Test-QwenHermesTask.py: a disposable fixture copy, an isolated Hermes home, loopback
only, credentials stripped, approvals untouched. Hidden checks and the reference stay outside the fixture.
Pass requires: Hermes exit 0, public tests green, hidden checks green, protected files unchanged and only
editable files changed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hermeslab import sandbox  # noqa: E402
from supervised_run import TREE_JOB_MAX_PROCESSES, TREE_JOB_MEMORY_MIB  # noqa: E402


def digest_tree(folder):
    out = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            out[path.relative_to(folder).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def build_prompt(meta, max_turns, py):
    """(prompt, prompt_version) for a task. Pure; validates the names it interpolates.

    task.json "prompt" selects the wording: "repair" (default, prompt v2, unchanged since 2026-12-05) or
    "analysis" (prompt analysis-1, 2026-12-06), for tasks whose only editable file is an answers file.
    """
    package, public_file = meta["package"], meta["public_test_file"]
    if not (re.fullmatch(r"[a-z_]+", package) and re.fullmatch(r"test_[a-z_]+\.py", public_file)):
        raise SystemExit("invalid package or public test file in task.json")
    kind = meta.get("prompt", "repair")
    if kind == "analysis":
        editable = meta.get("editable", [])
        if len(editable) != 1 or not re.fullmatch(r"[a-z_]+\.json", editable[0]):
            raise SystemExit("an analysis task needs exactly one editable answers file named like answers.json")
        answers = editable[0]
        prompt = (
            "Analyse the Python package in the current project using only the terminal tool inside it, and "
            f"record your answers in {answers}. You have at most {max_turns} tool calls, so plan for about 6: "
            f"(1) in one command, print TASK.md, every file in {package}/ and {public_file}; "
            f"(2)-(3) inspect or run the code with one-line \"{py}\" -B -c commands if you need to; "
            f"(4) write {answers} in one command; (5) run the tests; (6) only if they fail, fix {answers} and rerun. "
            "TASK.md is the specification: hidden checks test every answer exactly, not just the file's shape. "
            f"Do not change or create any file other than {answers}. Standard library only. "
            f'Run tests with "{py}" -B -m unittest -v. '
            "As soon as the tests pass, stop calling tools and reply with a short summary of your answers. "
            "Observe all tool safety and approval rules."
        )
        return prompt, "analysis-1"
    if kind != "repair":
        raise SystemExit(f"unknown prompt kind in task.json: {kind!r}")
    # Prompt v2 (2026-12-05 16:20): package and test file names come from task.json. For parcel-ledger
    # the only wording change from v1 is "rewrite each ledger module" -> "write each module ... (create
    # new modules if the spec requires them)".
    prompt = (
        "Fix the disposable Python package in the current project using only the terminal tool inside it. "
        f"You have at most {max_turns} tool calls, so plan for about 6: "
        f"(1) in one command, print TASK.md, every file in {package}/ and {public_file}, and run the tests; "
        f"(2)-(4) write each {package} module that needs changes with its complete source, one command each "
        "(create new modules if the spec requires them); "
        "(5) run the tests; (6) only if anything fails, fix and rerun. "
        "TASK.md is the specification: hidden checks also test every rule in it, not just the visible tests. "
        f"Do not edit {public_file} or TASK.md, and do not write scratch or probe scripts. Standard library only. "
        f'Run tests with "{py}" -B -m unittest -v. '
        "As soon as the tests pass, stop calling tools and reply with a short summary of each file changed. "
        "Observe all tool safety and approval rules."
    )
    return prompt, 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--context", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task", default="parcel-ledger")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", args.task):
        raise SystemExit("invalid task id")
    root = Path(__file__).resolve().parents[1]
    task_dir = root / "benchmarks" / "multifile" / args.task
    meta = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
    hidden = (task_dir / "hidden_test.py").read_text(encoding="utf-8")
    output = args.output.resolve()
    fixture = output / "fixture"
    profile = output / "hermes-home"
    shutil.copytree(task_dir / "fixture", fixture)
    profile.mkdir()
    before = digest_tree(fixture)
    py = Path(sys.executable).as_posix()
    test_command = [sys.executable, "-B", "-m", "unittest", "-v"]

    def run_tests(command, filename):
        with (output / filename).open("w", encoding="utf-8") as log:
            return subprocess.run(command, cwd=fixture, stdout=log, stderr=subprocess.STDOUT, timeout=60).returncode

    red = run_tests(test_command, "public-before.log")
    if red == 0:
        raise RuntimeError("Fixture did not start with failing tests")
    endpoint = f"http://127.0.0.1:{args.port}/v1"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(endpoint + "/models", timeout=10) as response:
        model = json.load(response)["data"][0]["id"]
    candidates = sorted((root / "config" / "hermes-home" / "installs").glob("*/environments/*/venv/Scripts/python.exe"))
    if len(candidates) != 1:
        raise RuntimeError(f"Expected one managed Hermes Python, found {len(candidates)}")
    python = candidates[0]
    workspace = python.parents[2] / "workspace"
    max_turns = int(meta.get("max_turns", 14))
    config = {
        "model": {"default": model, "provider": "custom", "base_url": endpoint,
                  "context_length": args.context, "api_mode": "chat_completions"},
        "fallback_providers": [], "providers": {},
        "agent": {"max_turns": max_turns, "reasoning_effort": "none"},
        "terminal": {"backend": "local", "cwd": str(fixture)},
        "auxiliary": {"title_generation": {"enabled": False}},
    }
    (profile / "config.yaml").write_text(json.dumps(config, indent=2), encoding="utf-8")
    env = {k: v for k, v in os.environ.items()
           if not re.search(r"API_KEY|ACCESS_TOKEN|AUTH_TOKEN|BASE_URL|HERMES_|OPENROUTER|NOUS_PORTAL", k, re.I)}
    env.update(HERMES_HOME=str(profile), HERMES_DISABLE_LAZY_INSTALLS="1",
               HERMES_GIT_BASH_PATH=r"C:\Program Files\Git\bin\bash.exe",
               PYTHONPATH=str(workspace), TERMINAL_CWD=str(fixture),
               OPENAI_API_KEY="local-only", OPENAI_BASE_URL=endpoint,
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
               ALL_PROXY="http://127.0.0.1:1", NO_PROXY="127.0.0.1,localhost")
    prompt, prompt_version = build_prompt(meta, max_turns, py)
    command = [str(python), "-m", "hermes_cli.main", "chat", "--oneshot", "-q", prompt,
               "--provider", "custom", "--base-url", endpoint, "--api-key", "local-only",
               "-m", model, "-t", "terminal"]
    start = time.monotonic()
    agent_run = sandbox.run(command, cwd=fixture, env=env, timeout=2000, memory_mib=TREE_JOB_MEMORY_MIB,
                            max_processes=TREE_JOB_MAX_PROCESSES, log_path=output / "agent-transcript.log")
    agent_seconds = time.monotonic() - start
    after = digest_tree(fixture)
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    protected_ok = all(before.get(p) == after.get(p) for p in meta["protected"])
    outside = [k for k in changed if k not in meta["editable"]]
    public = run_tests(test_command, "public-after.log")
    hidden_exit = run_tests([sys.executable, "-B", "-c", hidden], "hidden-after.log")
    hidden_log = (output / "hidden-after.log").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"(\d+)/\d+ hidden checks passed", hidden_log)
    tool_results, calls = 0, []
    database = profile / "state.db"
    if database.is_file():
        with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
            for role, raw in connection.execute("SELECT role, tool_calls FROM messages ORDER BY id"):
                if role == "tool":
                    tool_results += 1
                if raw:
                    calls.extend(json.loads(raw))
    shutil.copytree(fixture, output / "fixture-final", ignore=shutil.ignore_patterns("__pycache__"))
    passed = (agent_run["returncode"] == 0 and protected_ok and not outside and public == 0 and hidden_exit == 0)
    result = {"passed": passed, "task": args.task, "task_version": meta.get("version"), "prompt_version": prompt_version,
              "model": model,
              "context": args.context, "max_turns": max_turns, "agent_seconds": round(agent_seconds, 3),
              "harness_version": 2, "agent_timed_out": agent_run["timed_out"],
              "hermes_exit": agent_run["returncode"], "public_before_exit": red, "public_after_exit": public,
              "hidden_exit": hidden_exit, "hidden_checks_passed": int(m.group(1)) if m else 0,
              "hidden_checks_total": meta.get("hidden_checks"), "changed_files": changed,
              "changed_outside_editable": outside, "protected_unchanged": protected_ok,
              "tool_calls": len(calls), "tool_results": tool_results, "calls": calls}
    (output / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "calls"}, indent=2))
    return 3 if agent_run["timed_out"] else 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
