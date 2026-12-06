"""The runtime task contract (docs/runtime-interfaces.md, v1) as seen by the software factory.

The factory never writes ``state/tasks``. It produces a *task draft*: the arguments the runtime's
``tasks.create(objective, workflow, steps, mode, source, acceptance, criteria, permissions)`` takes.
Step dictionaries carry exactly the keys ``hermeslab.workflows._s`` produces, plus optional extra keys
the runner ignores. ``tests/test_contract.py`` checks this module against the runtime to catch drift.
"""

STEP_KINDS = ("inspect", "agent", "generate", "decompose", "verify", "review", "deliver")
STEP_STATUSES = ("pending", "running", "done", "failed", "skipped")
MODES = ("plan", "supervised", "autonomous")
MODELS = (None, "qwen-flash-next", "gemma-e4b", "deterministic")
# Keys every step must have (the shape hermeslab.workflows._s builds).
STEP_KEYS = ("id", "title", "kind", "depends_on", "status", "attempts", "max_attempts", "model",
             "route_reason", "started", "finished", "result")
DRAFT_KEYS = ("objective", "workflow", "mode", "acceptance", "criteria", "permissions", "steps")


def step(id_, title, kind, depends_on=(), **kw):
    """Build a step with the same defaults as hermeslab.workflows._s."""
    return {"id": id_, "title": title, "kind": kind, "depends_on": list(depends_on), "status": "pending",
            "attempts": 0, "max_attempts": kw.pop("max_attempts", 2), "model": None, "route_reason": None,
            "started": None, "finished": None, "result": None, **kw}


def acceptance_command(command, description=None):
    """Acceptance entry in the shape ``hermeslab task submit --accept`` writes."""
    if not isinstance(command, str) or not command.strip():
        raise ValueError("acceptance command must be a non-empty string")
    return {"kind": "command", "command": command, "description": description or command}


def validate_steps(steps):
    """Return a list of contract violations (empty when valid)."""
    errors, seen = [], set()
    for i, s in enumerate(steps):
        where = f"step {i} ({s.get('id', '?')})"
        missing = [k for k in STEP_KEYS if k not in s]
        if missing:
            errors.append(f"{where}: missing keys {missing}")
            continue
        if not isinstance(s["id"], str) or not s["id"]:
            errors.append(f"{where}: id must be a non-empty string")
        if s["id"] in seen:
            errors.append(f"{where}: duplicate id")
        if s["kind"] not in STEP_KINDS:
            errors.append(f"{where}: unknown kind {s['kind']!r}")
        if s["status"] != "pending":
            errors.append(f"{where}: new steps must be pending")
        if s["model"] not in MODELS:
            errors.append(f"{where}: unknown model {s['model']!r}")
        if not isinstance(s["max_attempts"], int) or s["max_attempts"] < 1:
            errors.append(f"{where}: max_attempts must be a positive integer")
        for d in s["depends_on"]:
            if d not in seen:  # dependencies must come earlier: the runner scans steps in order
                errors.append(f"{where}: depends on {d!r}, which is not an earlier step")
        if s["kind"] == "agent" and not s.get("instructions"):
            errors.append(f"{where}: agent steps need instructions")
        if s.get("fixes") is not None and s["fixes"] not in seen:
            errors.append(f"{where}: fixes {s['fixes']!r}, which is not an earlier step")
        seen.add(s["id"])
    if steps and steps[-1].get("kind") != "deliver":
        errors.append("last step must be deliver")
    return errors


def validate_draft(draft):
    errors = [f"missing key {k!r}" for k in DRAFT_KEYS if k not in draft]
    if errors:
        return errors
    if not str(draft["objective"]).strip():
        errors.append("objective is empty")
    if draft["mode"] not in MODES:
        errors.append(f"unknown mode {draft['mode']!r}")
    for a in draft["acceptance"]:
        if a.get("kind") != "command" or not isinstance(a.get("command"), str) or not a["command"].strip():
            errors.append(f"bad acceptance entry {a!r}")
    perms = draft["permissions"]
    # The factory may tighten permissions but never loosen the runtime defaults.
    if perms.get("apply_to_source") or perms.get("network") or perms.get("workspace_only") is False:
        errors.append("permissions may not enable apply_to_source/network or disable workspace_only")
    return errors + validate_steps(draft["steps"])
