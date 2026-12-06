"""Run the native Hermes agent against the local session, isolated per step.

Same isolation as the verified benchmark harnesses: a fresh HERMES_HOME per step, loopback-only provider,
credentials and proxies stripped, Hermes's own tool approvals untouched, terminal cwd = task workspace.
"""
import json
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

import psutil

from . import ownership
from .paths import ROOT, SESSION_ACTIVITY

GIT_BASH = r"C:\Program Files\Git\bin\bash.exe"


def hermes_python():
    found = sorted((ROOT / "config" / "hermes-home" / "installs").glob("*/environments/*/venv/Scripts/python.exe"))
    if len(found) != 1:
        raise RuntimeError(f"expected one managed Hermes Python, found {len(found)}")
    return found[0]


def profile_env(profile: Path, session, workspace: Path, max_turns: int, toolsets=("terminal",)):
    endpoint = f"http://127.0.0.1:{session['port']}/v1"
    python = hermes_python()
    profile.mkdir(parents=True, exist_ok=True)
    config = {
        "model": {"default": session["model_id"], "provider": "custom", "base_url": endpoint,
                  "context_length": session["context"], "api_mode": "chat_completions"},
        "fallback_providers": [], "providers": {},
        "agent": {"max_turns": max_turns, "reasoning_effort": "none"},
        "terminal": {"backend": "local", "cwd": str(workspace)},
        "auxiliary": {"title_generation": {"enabled": False}},
    }
    (profile / "config.yaml").write_text(json.dumps(config, indent=2), encoding="utf-8")
    env = {k: v for k, v in os.environ.items()
           if not re.search(r"API_KEY|ACCESS_TOKEN|AUTH_TOKEN|BASE_URL|HERMES_|OPENROUTER|NOUS_PORTAL", k, re.I)}
    env.update(HERMES_HOME=str(profile), HERMES_DISABLE_LAZY_INSTALLS="1", HERMES_GIT_BASH_PATH=GIT_BASH,
               PYTHONPATH=str(python.parents[2] / "workspace"), TERMINAL_CWD=str(workspace),
               OPENAI_API_KEY="local-only", OPENAI_BASE_URL=endpoint,
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1",
               NO_PROXY="127.0.0.1,localhost")
    base = [str(python), "-m", "hermes_cli.main", "chat", "--provider", "custom", "--base-url", endpoint,
            "--api-key", "local-only", "-m", session["model_id"], "-t", ",".join(toolsets)]
    return base, env


def read_state(profile: Path):
    """Tool calls, tool results and the last assistant text from the step's Hermes state.db."""
    calls, results, final = [], 0, None
    db = profile / "state.db"
    if not db.is_file():
        return {"tool_calls": calls, "tool_results": results, "final": final}
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as con:
        cols = {r[1] for r in con.execute("PRAGMA table_info(messages)")}
        content = "content" if "content" in cols else "NULL"
        for role, text, raw in con.execute(f"SELECT role, {content}, tool_calls FROM messages ORDER BY id"):
            if role == "tool":
                results += 1
            if raw:
                try:
                    calls.extend(json.loads(raw))
                except ValueError:
                    pass
            if role == "assistant" and text:
                final = text
    return {"tool_calls": calls, "tool_results": results, "final": final}


def run_agent(prompt, session, workspace: Path, step_dir: Path, max_turns=14, toolsets=("terminal",),
              timeout=2400, cancelled=lambda: False):
    step_dir.mkdir(parents=True, exist_ok=True)
    profile = step_dir / "hermes-home"
    base, env = profile_env(profile, session, workspace, max_turns, toolsets)
    cmd = base[:4] + ["--oneshot", "-q", prompt] + base[4:]
    owned = {}
    t = time.monotonic()
    outcome = {"timed_out": False, "cancelled": False}
    with (step_dir / "agent-transcript.log").open("w", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, cwd=workspace, env=env, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        root = psutil.Process(proc.pid)
        owned[proc.pid] = ownership.identity(root)
        last_touch = 0
        while proc.poll() is None:
            ownership.collect_descendants(root, owned)
            if time.monotonic() - last_touch > 30:
                SESSION_ACTIVITY.touch()
                last_touch = time.monotonic()
            if time.monotonic() - t > timeout:
                outcome["timed_out"] = True
                break
            if cancelled():
                outcome["cancelled"] = True
                break
            time.sleep(0.5)
        if proc.poll() is None:
            outcome["cleanup"] = ownership.terminate_owned(list(owned.values()))
        else:
            # Hermes one-shot chat leaves a detached `gateway run --idle-exit` (~316 MiB) that lives up to
            # gateway.unmanaged_idle_exit_seconds (600 s) after the chat exits. Its HERMES_HOME is this step's
            # private profile, so nothing reuses it: end the step's verified-owned leftovers now.
            left = [r for r in owned.values() if ownership.alive(r)]
            if left:
                mib = 0
                for r in left:
                    p = ownership.still_ours(r)
                    try:
                        mib += p.memory_info().rss / 2**20 if p else 0
                    except psutil.Error:
                        pass
                outcome["leftover_cleanup"] = dict(ownership.terminate_owned(left), rss_mib=round(mib))
    outcome.update(returncode=proc.poll(), seconds=round(time.monotonic() - t, 1), **read_state(profile))
    outcome["tool_call_count"] = len(outcome.pop("tool_calls"))
    return outcome


def interactive(session, workspace: Path, profile: Path, max_turns=30):
    """Hand the terminal to Hermes's own interactive chat, wired to the local session."""
    base, env = profile_env(profile, session, workspace, max_turns, toolsets=("terminal", "file"))
    return subprocess.call(base, cwd=workspace, env=env)
