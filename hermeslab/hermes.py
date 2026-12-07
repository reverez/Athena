"""Run the native Hermes agent against the local session, isolated per step.

Same isolation as the verified benchmark harnesses: a fresh HERMES_HOME per step, loopback-only provider,
credentials and proxies stripped, Hermes's own tool approvals untouched, terminal cwd = task workspace.
"""
import ast
from contextlib import closing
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
# Process termination an agent may not run itself (#136): by image name, wildcard, bare PID or any other form whose
# command cannot prove that the target is a process it started. hermeslab/smoke.py starts a program in its own job
# object and closes only that job's members. Hermes matches approvals.deny globs case-insensitively against the whole
# command and against each command word's projection (executable basename + rest of that command), after its quote
# and escape normalization, BEFORE yolo, approvals.mode=off or the smart guardian (approval/floors.py). This is a
# filter, not isolation: a script or interpreter that a permitted command runs is not inspected (#11, and
# docs/execution-boundary.md).
PROCESS_TERMINATION_DENY = (
    "*taskkill*", "*tskill*", "*pskill*", "*killall*", "*pkill*", "*killpg*", "kill", "kill *",
    "*stop-process*", "spps", "spps *", "*wmic*process*", "*win32_process*", "*terminateprocess*",
    "*get-process*kill*", "*gps *kill*",  # Get-Process objects' Kill() method
    # Encoded PowerShell hides the command from every rule.
    "*-encodedcommand*", "*powershell* -e *", "*powershell* -ec *", "*powershell* -enc *", "*pwsh* -e *",
    "*pwsh* -ec *", "*pwsh* -enc *",
)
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


# Hermes's shared-metrics consent (hermes_cli/observability/shared_metrics_consent.py). hermeslab rewrites
# config.yaml at every launch, which erased the "No thanks" Hermes saved there, so the first-run offer was shown on
# every agent launch (P0-1, 2026-12-06). The answer is pre-seeded as off, with the offer version read from the
# installed source so an upgrade that re-asks is still settled; this constant is the fallback.
METRICS_OFFER_VERSION = 2
CONSENT_SOURCE = Path("hermes_cli") / "observability" / "shared_metrics_consent.py"
# The only provider hermeslab configures. Anything else in a profile's config means Hermes was told to use
# another (possibly cloud) provider during the session, e.g. after its error text suggested `hermes fallback add`.
LOCAL_PROVIDER = "custom:athena-local"
MAX_CONFIG_BYTES = 1024 * 1024
NO_FALLBACK_NOTE = "Keep the managed profile and its local model when recovering an inference session."


def metrics_offer_version(workspace: Path):
    """OFFER_VERSION from the installed Hermes source, read statically; the fallback constant otherwise."""
    try:
        tree = ast.parse((Path(workspace) / CONSENT_SOURCE).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return METRICS_OFFER_VERSION
    for node in tree.body:
        if (isinstance(node, ast.Assign) and any(isinstance(n, ast.Name) and n.id == "OFFER_VERSION"
                                                 for n in node.targets)
                and isinstance(node.value, ast.Constant) and type(node.value.value) is int):
            return node.value.value
    return METRICS_OFFER_VERSION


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
        "approvals": {"deny": list(PROCESS_TERMINATION_DENY)},
        "kanban": {"dispatch_in_gateway": False},
        "telemetry": {"shared_metrics": {"enabled": False, "send": False,
                                         "offer_version": metrics_offer_version(python.parents[2] / "workspace")}},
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


def _unique_mapping(pairs):
    out = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in out:
            raise ValueError("ambiguous configuration mapping")
        out[key] = value
    return out


def _read_config(text):
    try:
        return json.loads(text, object_pairs_hook=_unique_mapping,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite JSON")))
    except json.JSONDecodeError:
        # An optional YAML reader is used only for rewritten profiles. Reject
        # duplicate/non-string keys rather than silently picking a route.
        import yaml

        class StrictLoader(yaml.SafeLoader):
            def construct_mapping(self, node, deep=False):
                keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
                _unique_mapping((key, None) for key in keys)
                return super().construct_mapping(node, deep=deep)

        return yaml.load(text, Loader=StrictLoader)


def config_drift(profile: Path, expected=None):
    """Advisory check of configured routes, not an egress or isolation guarantee.

    expected is the immutable (endpoint, model_id, context) captured at launch.
    Without it, only internally consistent loopback configuration is checked.
    Never echo arbitrary configuration values or parser exception contents.
    """
    try:
        with (profile / "config.yaml").open("rb") as stream:
            raw = stream.read(MAX_CONFIG_BYTES + 1)
        if len(raw) > MAX_CONFIG_BYTES:
            return ["config.yaml exceeds advisory review size limit"]
        text = raw.decode("utf-8")
    except FileNotFoundError:
        return ["config.yaml is missing"]
    except (OSError, UnicodeError):
        return ["config.yaml is unreadable"]
    try:
        cfg = _read_config(text)
    except ImportError:
        return ["Hermes changed config.yaml and it cannot be checked here (no YAML reader)"]
    except Exception:  # noqa: BLE001 - unreadable or ambiguous is not safe
        return ["config.yaml cannot be parsed unambiguously"]
    if not isinstance(cfg, dict):
        return ["config.yaml is not a mapping"]
    problems = []
    model = cfg.get("model")
    if not isinstance(model, dict):
        return ["model route is missing or malformed"]
    endpoint, model_id, ctx = expected if expected is not None else (
        model.get("base_url"), model.get("default"), model.get("context_length"))
    # Match the managed broker's exact loopback URL shape; no DNS resolution.
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/v1", endpoint) if isinstance(endpoint, str) else None
    if not match or int(match[1]) > 65535 or not isinstance(model_id, str) or not model_id or type(ctx) is not int or ctx <= 0:
        return ["expected local route is invalid"]

    def matches(route, fields):
        return isinstance(route, dict) and all(
            key in route and type(route[key]) is type(value) and route[key] == value
            for key, value in fields.items())

    transport = {"base_url": endpoint, "api_mode": "chat_completions", "api_key": "local-only"}
    if model.get("provider") != LOCAL_PROVIDER:
        problems.append("model provider is not the managed local provider")
    if not matches(model, {"base_url": endpoint, "default": model_id,
                           "context_length": ctx, "api_mode": "chat_completions"}):
        problems.append("model route differs from expected local route")
    providers = cfg.get("providers")
    if not isinstance(providers, dict) or set(providers) != {"athena-local"}:
        problems.append("providers added or managed provider missing/malformed")
    elif not matches(providers["athena-local"], {**transport, "default_model": model_id}):
        problems.append("managed provider route differs from expected local route")
    if not matches(cfg, {"fallback_providers": [], "fallback_model": None}):
        problems.append("fallback configuration is not explicitly disabled")
    auxiliary = cfg.get("auxiliary")
    route = {**transport, "model": model_id}
    if not isinstance(auxiliary, dict):
        problems.append("auxiliary routes missing or malformed")
    else:
        if set(auxiliary) != set(AUXILIARY_ROUTES):
            problems.append("auxiliary route membership differs from managed routes")
        for name in AUXILIARY_ROUTES:
            entry = auxiliary.get(name)
            if (not matches(entry, {**route, "provider": "custom", "fallback_chain": []})
                    or entry.get("fallback_providers")):
                problems.append(f"auxiliary route {name} is not pinned to the local model")
    delegation = cfg.get("delegation")
    if (not matches(delegation, {**route, "fallback_providers": []})
            or delegation.get("fallback_chain") or delegation.get("provider") not in (None, "custom")):
        problems.append("delegation route is not pinned to the local model")
    approvals = cfg.get("approvals")
    deny = approvals.get("deny") if isinstance(approvals, dict) else None
    if not isinstance(deny, list) or not set(PROCESS_TERMINATION_DENY) <= {d for d in deny if isinstance(d, str)}:
        problems.append("process termination deny rules are missing")
    return problems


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
_ACTIVITY_REGISTRY_MAX_BYTES = 256 * 1024
_ACTIVITY_READ_S = 0.05
_ACTIVITY_MESSAGE_WINDOW = 32
# Bound an observed turn independently of Hermes renewing its SQLite lease.
# Match the managed chat client's normal request budget.
_ACTIVITY_TURN_MAX_S = 900


def _active_conversation(path, owned):
    """Resolve the installed Hermes CLI's current conversation by live process identity."""
    with path.open("rb") as stream:
        data = stream.read(_ACTIVITY_REGISTRY_MAX_BYTES + 1)
    if len(data) > _ACTIVITY_REGISTRY_MAX_BYTES:
        raise ValueError("oversize activity registry")
    registry = json.loads(data)
    if not isinstance(registry, dict) or not isinstance(registry.get("entries"), list):
        raise ValueError("invalid activity registry")
    matches = {}
    for entry in registry["entries"]:
        if not isinstance(entry, dict) or entry.get("surface") != "cli" or type(entry.get("pid")) is not int:
            continue
        owner = owned.get(entry["pid"])
        session_id = entry.get("session_id")
        if (owner and entry.get("process_start_time") == owner["create_time"]
                and isinstance(session_id, str) and 0 < len(session_id) <= 512 and ownership.alive(owner)):
            matches[session_id, owner["pid"]] = owner
    if len(matches) != 1:
        raise ValueError("interactive conversation could not be resolved")
    (session_id, _), owner = next(iter(matches.items()))
    return session_id, owner


def _conversation_progress(path, session_id, owner, bound_after):
    """Read a bounded indexed transcript tail and an owned, live turn lease without reading messages."""
    limit = time.monotonic() + _ACTIVITY_READ_S
    now = time.time()
    earliest_turn = max(bound_after, owner["create_time"], now - _ACTIVITY_TURN_MAX_S)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=_ACTIVITY_READ_S)) as db:
        db.set_progress_handler(lambda: int(time.monotonic() >= limit), 100)
        # Keep both reads on one WAL snapshot. The index avoids a full scan or sort on each heartbeat.
        db.execute("BEGIN")
        tail = db.execute(
            """SELECT id FROM (
                   SELECT id, role, active, compacted, _compressed_summary FROM messages
                   INDEXED BY idx_messages_session_id WHERE session_id = ? ORDER BY id DESC LIMIT ?
               ) WHERE role IN ('user', 'assistant', 'tool') AND active = 1
                 AND compacted = 0 AND _compressed_summary = 0 ORDER BY id DESC LIMIT 1""",
            (session_id, _ACTIVITY_MESSAGE_WINDOW),
        ).fetchone()
        turn = db.execute(
            """WITH RECURSIVE scope(id, depth) AS (
                   SELECT ?, 0
                   UNION ALL
                   SELECT parent.id, scope.depth + 1 FROM scope
                   JOIN sessions AS current ON current.id = scope.id
                   JOIN sessions AS parent ON parent.id = current.parent_session_id
                   WHERE parent.end_reason = 'compression' AND scope.depth < 7
                     AND current.source != 'tool'
                     AND NOT CASE WHEN json_valid(current.model_config) THEN parent.id IN (
                         COALESCE(json_extract(current.model_config, '$._branched_from'), ''),
                         COALESCE(json_extract(current.model_config, '$._delegate_from'), ''),
                         COALESCE(json_extract(current.model_config, '$._reset_from'), '')
                     ) ELSE 0 END
               )
               SELECT acquired_at FROM scope JOIN session_turn_leases AS turn ON turn.conversation_id = scope.id
               WHERE turn.holder LIKE ? AND turn.acquired_at BETWEEN ? AND ? AND turn.expires_at > ?
               ORDER BY scope.depth LIMIT 1""",
            (session_id, f"pid={owner['pid']}:turn=%", earliest_turn, now, now),
        ).fetchone()
    return (tail[0] if tail else 0), turn is not None


class HermesProgress:
    """Sample conversation progress, an active turn, and verified tool descendants."""

    def __init__(self, profile: Path, root, owned: dict, on_drift=None, expected_route=None,
                 on_progress_unavailable=None):
        self.db = profile.resolve() / "state.db"
        self.registry = profile / "runtime" / "active_sessions.json"
        self.root, self.owned = root, owned
        self.on_progress_unavailable = on_progress_unavailable
        self.reset_progress()
        self.config = profile / "config.yaml"
        self.on_drift, self.drift = on_drift, None
        self.expected_route = expected_route

    def check_config(self):
        """Inspect bounded config bytes on each check until a warning is retained.

        A matching file timestamp cannot prove unchanged bytes. Inspect on the
        first poll and on exit as well as normal heartbeats.
        """
        if self.drift:
            return self.drift
        problems = config_drift(self.config.parent, self.expected_route)
        if problems:
            self.drift = problems
            if self.on_drift:
                self.on_drift(problems)
        return self.drift

    def reset_progress(self):
        """Baseline history on registration and prevent a pre-restart turn from protecting a new session."""
        self.bound_after = time.time()
        self.conversation = None
        self.message_id = None
        self.unavailable_checks = 0

    def conversation_running(self):
        try:
            session_id, owner = _active_conversation(self.registry, self.owned)
            stat = self.db.stat()
            scope = (session_id, owner["pid"], owner["create_time"], stat.st_dev, stat.st_ino)
            newest, in_turn = _conversation_progress(self.db, session_id, owner, self.bound_after)
        except (OSError, ValueError, RecursionError, sqlite3.Error):
            self.conversation = self.message_id = None
            self.unavailable_checks += 1
            if self.unavailable_checks == 2 and self.on_progress_unavailable:
                self.on_progress_unavailable()
            return False
        self.unavailable_checks = 0
        if scope != self.conversation:
            self.conversation, self.message_id = scope, newest
            return in_turn
        advanced = newest > self.message_id
        self.message_id = max(self.message_id, newest)
        return advanced or in_turn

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
        try:
            self.check_config()
        except Exception:  # noqa: BLE001 - the drift check must not cost the activity signal
            pass
        tool_running = self.tool_running()
        return self.conversation_running() or tool_running


def interactive(session, workspace: Path, profile: Path, max_turns=30, resume=False, echo=print):
    """Hand the terminal to Hermes's own interactive chat, wired to the local session.

    Registered as an interactive client of that session (activity.Client): while Hermes makes progress the
    session's idle timer is fed; when Hermes exits the heartbeat stops and the record is removed. If the
    session becomes unavailable, the wrapper prints managed recovery steps and repeats them on exit
    if the loss remains unresolved. The wrapper can register with a verified replacement session with the
    original endpoint, model and context. Profile checks are periodic and advisory (#11). The
    Hermes conversation stays in this profile (resume=True passes --continue). Ctrl+C belongs to Hermes:
    it no longer kills Hermes through this wrapper. Leftover processes of this Hermes are ended on exit."""
    from . import activity
    from .session import recovery_text
    base, env = profile_env(profile, session, workspace, max_turns, toolsets=("terminal", "file"), interactive=True)
    expected_route = (client_base_url(session), session["model_id"], session["context"])
    cmd = base + (["--continue"] if resume else [])
    owned = {}
    lost = []
    probe = None

    def recovery(state):
        return recovery_text(session, observed=state, workspace=workspace)

    def on_lost(state):
        lost.append(state)
        echo("\n[hermeslab] " + recovery(state).replace("\n", "\n[hermeslab] "))

    def compatible(state):
        return (probe is not None
                and (client_base_url(state), state.get("model_id"), state.get("context")) == expected_route
                and not probe.check_config())

    def on_attach(state):
        probe.reset_progress()
        lost.clear()  # resolved: only a later loss is reported again after exit
        echo(f"\n[hermeslab] Local inference for {state.get('model')} is ready again. Activity registration resumed.")

    def on_drift(problems):
        echo("\n[hermeslab] WARNING: Hermes's managed configuration has changed or could not be verified: "
             + "; ".join(problems) + ". " + NO_FALLBACK_NOTE
             + f' Exit Hermes and relaunch with:  hermeslab agent --continue --workspace "{workspace}"')

    def on_progress_unavailable():
        echo("\n[hermeslab] WARNING: Unable to verify Hermes conversation activity. "
             f'Finish or stop the current turn, then exit and relaunch with:  hermeslab agent --continue --workspace "{workspace}"')

    with activity.Client(session, "interactive", on_lost=on_lost, reattach=compatible,
                         on_attach=on_attach) as client:
        proc = subprocess.Popen(cmd, cwd=workspace, env=env)
        try:
            root = psutil.Process(proc.pid)
            child = ownership.identity(root)
            owned[proc.pid] = child
            client.rec["child"] = child
            client.probe = probe = HermesProgress(profile, root, owned, on_drift=on_drift, expected_route=expected_route,
                                                 on_progress_unavailable=on_progress_unavailable)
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
                try:
                    probe.check_config()  # a change made just before exit is still reported
                except Exception:  # noqa: BLE001 - reporting must not skip the cleanup below
                    pass
            left = [r for r in owned.values() if ownership.alive(r)]
            if left:
                ownership.terminate_owned(left)
    if lost:
        echo("\n" + recovery(lost[-1]))
    return rc
