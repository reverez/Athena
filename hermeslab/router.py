"""Model routing: deterministic first, the specialist for bounded generation, Qwen for agents and reasoning.

Decisions consider the step's needs (tool calling is verified only on Qwen), what is already loaded
(switching costs a relaunch), free RAM (admission) and escalation history. Every decision records why.
"""
import psutil

from . import registry

import resource_supervisor as rs  # noqa: E402

DETERMINISTIC = {"inspect", "verify", "deliver", "review"}
SWITCH_COST_S = {"qwen-flash-next": 35, "gemma-e4b": 15}
BOUNDED_CHARS = 24000


def admissible(model, context, free_gib=None, loaded=None):
    """Can `model` run now? A loaded session is always usable; otherwise check RAM admission."""
    if loaded and loaded.get("model") == model:
        return True, "already loaded"
    spec = registry.models().get(model, {})
    if spec.get("status") != "verified":
        return False, f"{model} is not verified"
    free = free_gib if free_gib is not None else psutil.virtual_memory().available / 2**30
    if loaded:  # switching frees the loaded engine's memory; estimate conservatively from current free RAM + budget
        free += (loaded.get("ram_budget_gib") or 0) + 3
    if free < spec.get("min_free_gib", 12):
        return False, f"{free:.1f} GiB free < {spec.get('min_free_gib')} GiB needed"
    if spec["engine"] == "strata":
        adm = rs.admit_ram_budget(free, context)
        if adm["selected_gib"] is None:
            return False, adm["reason"]
        return True, f"admission would select {adm['selected_gib']} GiB"
    return True, f"{free:.1f} GiB free"


def route(step, task, loaded=None, free_gib=None, prompt_chars=0):
    """Return (model or 'deterministic' or None, reason). None means blocked: needs review."""
    kind = step["kind"]
    if kind in DETERMINISTIC:
        return "deterministic", "mechanical step, no model needed"
    if step.get("model_override"):
        return step["model_override"], "escalated or user-selected model"
    qwen, gemma = "qwen-flash-next", "gemma-e4b"
    q_ok, q_why = admissible(qwen, 65536, free_gib, loaded)
    if kind in ("agent", "decompose"):
        if q_ok:
            return qwen, f"{kind} needs verified tool calling / planning quality ({q_why})"
        return None, f"{kind} requires Qwen, which cannot start now: {q_why}"
    if kind == "generate":
        bounded = step.get("bounded") and prompt_chars <= BOUNDED_CHARS
        g_ok, g_why = admissible(gemma, 65536, free_gib, loaded)
        loaded_model = loaded.get("model") if loaded else None
        if bounded and loaded_model == gemma:
            return gemma, "bounded generation and the specialist is already loaded"
        if loaded_model == qwen and q_ok:
            return qwen, f"Qwen already loaded (switching costs ~{SWITCH_COST_S[gemma]} s)"
        if bounded and g_ok:
            return gemma, f"bounded generation ({prompt_chars} chars) suits the specialist ({g_why})"
        if q_ok:
            return qwen, f"unbounded or larger generation ({prompt_chars} chars); {q_why}"
        if g_ok:
            return gemma, f"Qwen unavailable ({q_why}); specialist fallback, result flagged for review"
        return None, f"no model can start now: Qwen {q_why}; Gemma {g_why}"
    return None, f"unknown step kind {kind}"


def escalate(model):
    return {"gemma-e4b": "qwen-flash-next"}.get(model)
