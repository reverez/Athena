"""Run the native Hermes agent against the local session, isolated per step.

Same isolation as the verified benchmark harnesses: a fresh HERMES_HOME per step, loopback-only provider,
credentials and proxies stripped, Hermes's own tool approvals untouched, terminal cwd = task workspace.
"""
import ast
import json
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

import psutil

from . import ownership, sandbox
from .broker import client_base_url
from .paths import ROOT, SESSION_ACTIVITY

GIT_BASH = r"C:\Program Files\Git\bin\bash.exe"
AUXILIARY_ROUTES = (
    "vision", "compression", "approval", "review", "mcp", "title_generation",
    "memory_query_rewrite", "tts_audio_tags", "voice_chat", "triage_specifier", "kanban_decomposer",
    "profile_describer", "goal_judge", "group_router", "curator", "monitor", "background_review",
    "moa_reference", "moa_aggregator",
    # Named at call sites of the installed Hermes but absent from its config defaults: unconfigured tasks
    # resolve to provider "auto", so pin them too (#63).
    "cache_warm", "kanban_estimator",
)
AUXILIARY_TASK_KEYWORDS = ("task", "aux_task")
_MAY_NAME_TASK = re.compile(r"task\s*=")  # cheap prefilter (also matches aux_task=): only these files are parsed


def _auxiliary_tasks_in_defaults(tree):
    """Dict-valued keys of DEFAULT_CONFIG["auxiliary"] (scalar keys there are settings, not tasks)."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == "auxiliary" and isinstance(value, ast.Dict):
                    names.update(k.value for k, v in zip(value.keys, value.values)
                                 if isinstance(k, ast.Constant) and isinstance(k.value, str)
                                 and isinstance(v, (ast.Dict, ast.Call)))
    return names


def _auxiliary_task_registry(tree):
    """First elements of the _AUX_TASKS picker registry: [("vision", "Vision", "..."), ...]."""
    for node in ast.walk(tree):
        target = node.target if isinstance(node, ast.AnnAssign) else (
            node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else None)
        if isinstance(target, ast.Name) and target.id == "_AUX_TASKS" and isinstance(node.value, (ast.List, ast.Tuple)):
            return {e.elts[0].value for e in node.value.elts
                    if isinstance(e, ast.Tuple) and e.elts and isinstance(e.elts[0], ast.Constant)}
    return set()


class IncompleteAuxiliaryScan(RuntimeError):
    """Some Hermes source that may name an auxiliary task could not be read or parsed: coverage is unknown."""


def scan_auxiliary_tasks(workspace: Path):
    """Statically scan the Hermes sources under `workspace` (no import, no model).

    Returns {"tasks": set, "incomplete": [(relative path, reason)]}. Tasks come from config defaults, the task
    registry and literal task=/aux_task= call arguments; names starting with "__" are sentinels. A file that cannot
    be read, or that mentions task= but does not parse, is listed as incomplete rather than skipped, because it may
    name a task. Plugin tasks registered at runtime and dynamically built names are out of scope."""
    workspace = Path(workspace)
    defaults = workspace / "hermes_cli" / "config_defaults.py"
    registry = workspace / "hermes_cli" / "main_provider_setup.py"
    if not (defaults.is_file() and registry.is_file()):
        raise FileNotFoundError(f"not a Hermes source tree: {workspace}")
    names, incomplete = set(), []
    for path in sorted(workspace.rglob("*.py")):
        rel = path.relative_to(workspace).as_posix()
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            incomplete.append((rel, f"unreadable: {type(e).__name__}"))
            continue
        if path not in (defaults, registry) and not _MAY_NAME_TASK.search(text):
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError) as e:
            incomplete.append((rel, f"unparseable: {type(e).__name__}"))
            continue
        if path == defaults:
            names |= _auxiliary_tasks_in_defaults(tree)
        if path == registry:
            names |= _auxiliary_task_registry(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                names.update(k.value.value for k in node.keywords
                             if k.arg in AUXILIARY_TASK_KEYWORDS and isinstance(k.value, ast.Constant)
                             and isinstance(k.value.value, str))
    return {"tasks": {n for n in names if n and not n.startswith("__")}, "incomplete": incomplete}


def installed_auxiliary_tasks(workspace: Path):
    """The auxiliary task names of the Hermes at `workspace`; raises IncompleteAuxiliaryScan rather than return a
    partial set when any possibly task-bearing source could not be inspected."""
    scan = scan_auxiliary_tasks(workspace)
    if scan["incomplete"]:
        raise IncompleteAuxiliaryScan("; ".join(f"{p} ({why})" for p, why in scan["incomplete"]))
    return scan["tasks"]


def unrouted_auxiliary_tasks(workspace: Path):
    """Auxiliary tasks of the Hermes at `workspace` that the Athena profile would leave on provider "auto"."""
    return sorted(installed_auxiliary_tasks(workspace) - set(AUXILIARY_ROUTES))


def hermes_workspace():
    return hermes_python().parents[2] / "workspace"


def managed_hermes_pythons():
    return sorted((ROOT / "config" / "hermes-home" / "installs").glob("*/environments/*/venv/Scripts/python.exe"))


def hermes_python():
    found = managed_hermes_pythons()
    if len(found) != 1:
        raise RuntimeError(f"expected one managed Hermes Python, found {len(found)}")
    return found[0]


def profile_env(profile: Path, session, workspace: Path, max_turns: int, toolsets=("terminal",), interactive=False):
    endpoint = client_base_url(session)
    model_id = session["model_id"]
    transport = {"base_url": endpoint, "api_key": "local-only", "api_mode": "chat_completions"}
    route = {**transport, "model": model_id}
    python = hermes_python()
    profile.mkdir(parents=True, exist_ok=True)
    agent = {"max_turns": max_turns, "reasoning_effort": "none"}
    if interactive:
        # A dead loopback endpoint is not a transient provider outage: Hermes's defaults (3 Hermes retries
        # around 2 SDK retries, then 5 auto-recovery cycles of 15-60 s) would hide it for minutes. Fail the
        # turn within seconds; the hermeslab client prints local recovery steps (no fallback provider exists).
        agent.update(api_max_retries=1, auto_recovery_cycles=0)
    config = {
        "model": {"default": model_id, "provider": "custom:athena-local", "base_url": endpoint,
                  "context_length": session["context"], "api_mode": "chat_completions"},
        "providers": {"athena-local": {**transport, "default_model": model_id}},
        "fallback_providers": [], "fallback_model": None,
        "agent": agent,
        "terminal": {"backend": "local", "cwd": str(workspace)},
        "auxiliary": {task: {**route, "provider": "custom", "fallback_chain": []} for task in AUXILIARY_ROUTES},
        "delegation": {**route, "max_concurrent_children": 1, "max_spawn_depth": 1, "fallback_providers": []},
        "subagent_auto_approve": False,
        "kanban": {"dispatch_in_gateway": False},
    }
    config["auxiliary"]["title_generation"].update(enabled=False, model_upgrade_enabled=False)
    (profile / "config.yaml").write_text(json.dumps(config, indent=2), encoding="utf-8")
    env = sandbox.clean_env({
        "HERMES_HOME": str(profile), "HERMES_DISABLE_LAZY_INSTALLS": "1", "HERMES_GIT_BASH_PATH": GIT_BASH,
        "PYTHONPATH": str(python.parents[2] / "workspace"), "TERMINAL_CWD": str(workspace),
        "OPENAI_API_KEY": "local-only", "OPENAI_BASE_URL": endpoint, "NO_PROXY": "127.0.0.1,localhost",
    })
    base = [str(python), "-m", "hermes_cli.main", "chat", "--provider", "custom", "--base-url", endpoint,
            "--api-key", "local-only", "-m", model_id, "-t", ",".join(toolsets)]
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


HERMES_OWN = ("hermes_cli", "conhost.exe")


class HermesProgress:
    """Activity probe for an interactive Hermes: True when it made progress since the last call.

    Progress = Hermes wrote its session store (each user message, model reply and tool result lands in
    state.db), or a tool process is running under it (a long build or test run between model calls). Idle
    typing or reading produces neither, so a genuinely idle Hermes window still lets the session unload.
    Also records every descendant (ownership records) so leftovers can be ended when Hermes exits."""

    def __init__(self, profile: Path, root, owned: dict):
        self.files = [profile / "state.db", profile / "state.db-wal"]
        self.root, self.owned = root, owned
        self.last = self._stamp()

    def _stamp(self):
        return max((f.stat().st_mtime for f in self.files if f.exists()), default=0.0)

    def tool_running(self):
        try:
            children = self.root.children(recursive=True)
        except psutil.Error:
            return False
        busy = False
        for c in children:
            try:
                self.owned[c.pid] = ownership.identity(c)
                text = (c.name() + " " + " ".join(c.cmdline())).lower()
            except psutil.Error:
                continue
            if not any(k in text for k in HERMES_OWN):
                busy = True
        return busy

    def __call__(self):
        stamp = self._stamp()
        wrote, self.last = stamp > self.last, max(stamp, self.last)
        return self.tool_running() or wrote


def interactive(session, workspace: Path, profile: Path, max_turns=30, resume=False, echo=print):
    """Hand the terminal to Hermes's own interactive chat, wired to the local session.

    Registered as an interactive client of that session (activity.Client): while Hermes makes progress the
    session's idle timer is fed; when Hermes exits the heartbeat stops and the record is removed. If the
    session becomes unavailable, local recovery steps are printed at once and again after Hermes exits; the
    Hermes conversation stays in this profile (resume=True passes --continue). Ctrl+C belongs to Hermes:
    it no longer kills Hermes through this wrapper. Leftover processes of this Hermes are ended on exit."""
    from . import activity
    from .session import recovery_text
    base, env = profile_env(profile, session, workspace, max_turns, toolsets=("terminal", "file"), interactive=True)
    cmd = base + (["--continue"] if resume else [])
    owned = {}
    lost = []

    def on_lost(state):
        lost.append(state)
        echo("\n[hermeslab] " + recovery_text(state).replace("\n", "\n[hermeslab] "))

    with activity.Client(session, "interactive", on_lost=on_lost) as client:
        proc = subprocess.Popen(cmd, cwd=workspace, env=env)
        probe = None
        try:
            root = psutil.Process(proc.pid)
            child = ownership.identity(root)
            owned[proc.pid] = child
            client.rec["child"] = child
            client.probe = probe = HermesProgress(profile, root, owned)
        except psutil.Error:
            pass
        try:
            while True:
                try:
                    rc = proc.wait()
                    break
                except KeyboardInterrupt:  # the console's Ctrl+C reaches Hermes too; Hermes decides
                    continue
        finally:
            if probe:
                probe.tool_running()  # final collection of descendants
            left = [r for r in owned.values() if ownership.alive(r)]
            if left:
                ownership.terminate_owned(left)
    if lost:
        echo("\n" + recovery_text(lost[-1]))
    return rc
