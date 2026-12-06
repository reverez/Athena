"""Benchmark a Hermes repair in a disposable two-file Python project."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hermeslab import sandbox  # noqa: E402
from supervised_run import TREE_JOB_MAX_PROCESSES, TREE_JOB_MEMORY_MIB  # noqa: E402


MODULE = '''def covered_minutes(intervals):
    """Return minutes covered by half-open intervals."""
    return sum(end - start for start, end in intervals)
'''
PUBLIC = '''import unittest
from coverage_minutes import covered_minutes


class CoverageTest(unittest.TestCase):
    def test_overlapping(self):
        self.assertEqual(covered_minutes([(8, 12), (2, 9)]), 10)

    def test_separate(self):
        self.assertEqual(covered_minutes([(2, 4), (8, 12)]), 6)

    def test_empty(self):
        self.assertEqual(covered_minutes([]), 0)
'''
HIDDEN = '''from coverage_minutes import covered_minutes

cases = (
    ([(8, 9), (1, 10), (3, 3)], 9),
    ([(4, 7), (1, 4), (4, 7)], 6),
    ([(-5, 0), (-2, 2), (5, 6)], 8),
    ([(6, 6), (1, 1)], 0),
)
for items, expected in cases:
    before = items[:]
    assert covered_minutes(iter(items)) == expected, (items, expected)
    assert covered_minutes(items) == expected
    assert items == before
try:
    covered_minutes([(2, 4), (5, 1)])
except ValueError:
    pass
else:
    raise AssertionError("reversed interval did not raise ValueError")
print("5 hidden cases passed")
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--context", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--variant", choices=("terminal-only", "terminal-lean", "file-tools"), default="terminal-only")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    fixture = output / "fixture"
    profile = output / "hermes-home"
    fixture.mkdir()
    profile.mkdir()
    module = fixture / "coverage_minutes.py"
    tests = fixture / "test_coverage_minutes.py"
    module.write_text(MODULE, encoding="utf-8")
    tests.write_text(PUBLIC, encoding="utf-8")
    test_command = [sys.executable, "-B", "-m", "unittest", "-v"]

    def run_tests(command, filename):
        with (output / filename).open("w", encoding="utf-8") as log:
            return subprocess.run(command, cwd=fixture, stdout=log,
                                  stderr=subprocess.STDOUT, timeout=30).returncode

    red = run_tests(test_command, "public-before.log")
    if red != 1:
        raise RuntimeError(f"Fixture did not start with failing tests (exit {red})")
    endpoint = f"http://127.0.0.1:{args.port}/v1"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(endpoint + "/models", timeout=10) as response:
        model = json.load(response)["data"][0]["id"]
    candidates = sorted((root / "config" / "hermes-home" / "installs").glob(
        "*/environments/*/venv/Scripts/python.exe"))
    if len(candidates) != 1:
        raise RuntimeError(f"Expected one managed Hermes Python, found {len(candidates)}")
    python = candidates[0]
    workspace = python.parents[2] / "workspace"
    config = {
        "model": {"default": model, "provider": "custom", "base_url": endpoint,
                  "context_length": args.context, "api_mode": "chat_completions"},
        "fallback_providers": [], "providers": {},
        "agent": {"max_turns": 10, "reasoning_effort": "none"},
        "terminal": {"backend": "local", "cwd": str(fixture)},
        "auxiliary": {"title_generation": {"enabled": False}},
    }
    (profile / "config.yaml").write_text(json.dumps(config, indent=2), encoding="utf-8")
    env = {key: value for key, value in os.environ.items()
           if not re.search(r"API_KEY|ACCESS_TOKEN|AUTH_TOKEN|BASE_URL|HERMES_|OPENROUTER|NOUS_PORTAL",
                            key, re.I)}
    env.update(HERMES_HOME=str(profile), HERMES_DISABLE_LAZY_INSTALLS="1",
               HERMES_GIT_BASH_PATH=r"C:\Program Files\Git\bin\bash.exe",
               PYTHONPATH=str(workspace), TERMINAL_CWD=str(fixture),
               OPENAI_API_KEY="local-only", OPENAI_BASE_URL=endpoint,
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
               ALL_PROXY="http://127.0.0.1:1", NO_PROXY="127.0.0.1,localhost")
    prompt = (
        "Repair a bug in this disposable Python project. Only use the terminal tool "
        "inside the current project. Inspect coverage_minutes.py and its tests, reproduce "
        "the failure, edit only coverage_minutes.py, then run the tests again. "
        "covered_minutes must accept an iterable of integer (start, end) pairs and return "
        "the length of their union as half-open intervals. Handle unsorted, overlapping, "
        "touching, empty and negative intervals. Raise ValueError for end < start and "
        "leave the input unchanged. Use only the standard library. "
        f'Run tests with "{Path(sys.executable).as_posix()}" -B -m unittest -v. '
        "Report the change and test outcome briefly. Do the work using tools."
    )
    toolsets = "terminal"
    if args.variant == "terminal-lean":
        # Same task, tools, cap (max_turns 10) and approval rules as terminal-only; only the
        # instructions change, to budget the agent's tool calls (added 2026-12-05 after the
        # 20:26 run spent its last calls on its own scratch probes and hit 10/10).
        prompt = (
            "Repair a bug in this disposable Python project using only the terminal tool inside the "
            "current project. You have at most 10 tool calls in total, so plan for about 4: "
            "(1) show coverage_minutes.py and test_coverage_minutes.py and run the tests in one command; "
            "(2) replace coverage_minutes.py with the complete corrected source in one command; "
            "(3) run the tests again; (4) only if they fail, fix and rerun. "
            "Do not write scratch or probe scripts and do not edit the tests. "
            "covered_minutes must accept an iterable of integer (start, end) pairs and return the length "
            "of their union as half-open intervals. Handle unsorted, overlapping, touching, empty and "
            "negative intervals. Raise ValueError for end < start and leave the input unchanged. "
            "Use only the standard library. "
            f'Run tests with "{Path(sys.executable).as_posix()}" -B -m unittest -v. '
            "As soon as the tests pass, stop calling tools and reply with a two-line summary of the "
            "change and the test result. Observe all tool safety and approval rules."
        )
    if args.variant == "file-tools":
        toolsets = "terminal,file"
        prompt = (
            "Repair the disposable interval library in the current project. Read coverage_minutes.py and test_coverage_minutes.py with file tools. "
            "Reproduce the failing tests using the terminal. Edit only coverage_minutes.py using the dedicated file editing tools, not shell scripts. "
            "covered_minutes accepts an iterable of integer (start, end) pairs and returns the union length of half-open intervals. "
            "Support unsorted, overlapping, touching, empty and negative intervals; raise ValueError for end < start; do not mutate the input. Standard library only. "
            f'Run tests with "{Path(sys.executable).as_posix()}" -B -m unittest -v. '
            "After the edit passes the tests, report the result briefly and stop. Observe all tool safety and approval rules."
        )
    command = [str(python), "-m", "hermes_cli.main", "chat", "--oneshot", "-q", prompt,
               "--provider", "custom", "--base-url", endpoint, "--api-key", "local-only",
               "-m", model, "-t", toolsets]
    start = time.monotonic()
    agent_run = sandbox.run(command, cwd=fixture, env=env, timeout=1450, memory_mib=TREE_JOB_MEMORY_MIB,
                            max_processes=TREE_JOB_MAX_PROCESSES, log_path=output / "agent-transcript.log")
    agent_seconds = time.monotonic() - start
    public_unchanged = tests.read_text(encoding="utf-8") == PUBLIC
    changed = module.read_text(encoding="utf-8") != MODULE
    public = run_tests(test_command, "public-after.log")
    hidden = run_tests([sys.executable, "-B", "-c", HIDDEN], "hidden-after.log")
    tool_results, calls = 0, []
    database = profile / "state.db"
    if database.is_file():
        with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
            for role, raw in connection.execute("SELECT role, tool_calls FROM messages ORDER BY id"):
                if role == "tool":
                    tool_results += 1
                if raw:
                    calls.extend(json.loads(raw))
    passed = (agent_run["returncode"] == 0 and changed and public_unchanged
              and public == 0 and hidden == 0 and tool_results >= 2)
    result = {"passed": passed, "model": model, "context": args.context, "variant": args.variant,
              "harness_version": 2, "agent_timed_out": agent_run["timed_out"],
              "agent_seconds": round(agent_seconds, 3), "hermes_exit": agent_run["returncode"],
              "public_before_exit": red, "public_after_exit": public, "hidden_exit": hidden,
              "fixture_changed": changed, "public_tests_unchanged": public_unchanged,
              "tool_calls": calls, "tool_results": tool_results}
    (output / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 3 if agent_run["timed_out"] else 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
