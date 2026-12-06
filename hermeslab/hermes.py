"""Run the native Hermes agent against the local session, isolated per step.

Same isolation as the verified benchmark harnesses: a fresh HERMES_HOME per step, loopback-only provider,
credentials and proxies stripped, Hermes's own tool approvals untouched, terminal cwd = task workspace.
"""
import ast
import json
import os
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
)


# Hermes's shared-metrics consent (hermes_cli/observability/shared_metrics_consent.py). hermeslab rewrites
# config.yaml at every launch, which erased the "No thanks" Hermes saved there, so the first-run offer was shown on
# every agent launch (P0-1, 2026-12-06). The answer is pre-seeded as off, with the offer version read from the
# installed source so an upgrade that re-asks is still settled; this constant is the fallback.
METRICS_OFFER_VERSION = 2
CONSENT_SOURCE = Path("hermes_cli") / "observability" / "shared_metrics_consent.py"
# The only provider hermeslab configures. Anything else in a profile's config means Hermes was told to use
# another (possibly cloud) provider during the session, e.g. after its error text suggested `hermes fallback add`.
LOCAL_PROVIDER = "custom:athena-local"
NO_FALLBACK_NOTE = ("Athena keeps inference local: do not add a backup provider (`hermes fallback add`) or switch "
                    "models with /model, even when Hermes suggests it.")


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
    found = sorted((ROOT / "config" / "hermes-home" / "installs").glob("*/environments/*/venv/Scripts/python.exe"))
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


def config_drift(profile: Path):
    """Problems with the profile's config.yaml as Hermes left it: any provider other than the local one, or any
    fallback. hermeslab writes the file as JSON; Hermes rewrites it as YAML when a setting changes, which is read
    with PyYAML when available. An unreadable change is reported, never assumed safe. Advisory: it detects a
    configuration change after the fact and enforces nothing (#11)."""
    path = profile / "config.yaml"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ["config.yaml is missing"]
    except OSError as e:
        return [f"config.yaml is unreadable: {e!r}"[:200]]
    try:
        cfg = json.loads(text)
    except ValueError:
        try:
            import yaml
            cfg = yaml.safe_load(text)
        except ImportError:
            return ["Hermes changed config.yaml and it cannot be checked here (no YAML reader)"]
        except Exception as e:  # noqa: BLE001 - any parse failure is an unverifiable change
            return [f"config.yaml cannot be parsed: {e!r}"[:200]]
    if not isinstance(cfg, dict):
        return ["config.yaml is not a mapping"]
    problems = []
    model = cfg.get("model") if isinstance(cfg.get("model"), dict) else {}
    if model.get("provider") != LOCAL_PROVIDER:
        problems.append(f"model provider is {model.get('provider')!r}, not {LOCAL_PROVIDER!r}")
    providers = cfg.get("providers") if isinstance(cfg.get("providers"), dict) else {}
    extra = sorted(k for k in providers if k != LOCAL_PROVIDER.split(":", 1)[1])
    if extra:
        problems.append(f"providers added: {extra}")
    if cfg.get("fallback_providers") or cfg.get("fallback_model"):
        problems.append("a fallback provider is configured")
    for section in ("auxiliary", "delegation"):
        tasks = cfg.get(section) if isinstance(cfg.get(section), dict) else {}
        entries = tasks.items() if section == "auxiliary" else [(section, tasks)]
        for name, route in entries:
            if isinstance(route, dict) and (route.get("fallback_chain") or route.get("fallback_providers")
                                            or route.get("provider") not in (None, "custom")):
                problems.append(f"{section} route {name} is not pinned to the local model")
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


class HermesProgress:
    """Activity probe for an interactive Hermes: True when it made progress since the last call.

    Progress = Hermes wrote its session store (each user message, model reply and tool result lands in
    state.db), or a tool process is running under it (a long build or test run between model calls). Idle
    typing or reading produces neither, so a genuinely idle Hermes window still lets the session unload.
    Also records every descendant (ownership records) so leftovers can be ended when Hermes exits."""

    def __init__(self, profile: Path, root, owned: dict, on_drift=None):
        self.files = [profile / "state.db", profile / "state.db-wal"]
        self.root, self.owned = root, owned
        self.last = self._stamp()
        self.config = profile / "config.yaml"
        self.config_stamp = self._config_stamp()
        self.on_drift, self.drift = on_drift, None

    def _config_stamp(self):
        try:
            return self.config.stat().st_mtime_ns
        except OSError:
            return None

    def check_config(self):
        """Report (once) a provider or fallback change Hermes made to its configuration during the session."""
        stamp = self._config_stamp()
        if stamp == self.config_stamp or self.drift:
            return self.drift
        self.config_stamp = stamp
        problems = config_drift(self.config.parent)
        if problems:
            self.drift = problems
            if self.on_drift:
                self.on_drift(problems)
        return self.drift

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
        try:
            self.check_config()
        except Exception:  # noqa: BLE001 - the drift check must not cost the activity signal
            pass
        stamp = self._stamp()
        wrote, self.last = stamp > self.last, max(stamp, self.last)
        return self.tool_running() or wrote


def interactive(session, workspace: Path, profile: Path, max_turns=30, resume=False, echo=print):
    """Hand the terminal to Hermes's own interactive chat, wired to the local session.

    Registered as an interactive client of that session (activity.Client): while Hermes makes progress the
    session's idle timer is fed; when Hermes exits the heartbeat stops and the record is removed. If the
    session becomes unavailable, local recovery steps are printed at once, and again with the latest stop reason
    if it is still unavailable when Hermes exits. When a compatible session (same endpoint, model and context)
    becomes ready again, this Hermes re-attaches to it, so its tool runs keep that session alive too. A provider
    or fallback change Hermes makes to its configuration is reported at once (advisory, #11). The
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

    def compatible(state):
        return (client_base_url(state) == client_base_url(session) and state.get("model_id") == session["model_id"]
                and state.get("context") == session["context"])

    def on_attach(state):
        lost.clear()  # resolved: only a later loss is reported again after exit
        echo(f"\n[hermeslab] Local inference for {state.get('model')} is ready again; this Hermes is attached "
             "and its next message uses it.")

    def on_drift(problems):
        echo("\n[hermeslab] WARNING: Hermes's configuration no longer pins every route to the local model: "
             + "; ".join(problems) + ". " + NO_FALLBACK_NOTE
             + " Leave Hermes; the next  hermeslab agent  restores the local-only configuration.")

    with activity.Client(session, "interactive", on_lost=on_lost, reattach=compatible,
                         on_attach=on_attach) as client:
        proc = subprocess.Popen(cmd, cwd=workspace, env=env)
        probe = None
        try:
            root = psutil.Process(proc.pid)
            child = ownership.identity(root)
            owned[proc.pid] = child
            client.rec["child"] = child
            client.probe = probe = HermesProgress(profile, root, owned, on_drift=on_drift)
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
        echo("\n" + recovery_text(lost[-1]))
    return rc
