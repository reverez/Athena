"""Map a Spec Kit feature (spec/plan/tasks) onto the runtime task contract.

Spec Kit stage -> Athena workflow stage (docs/strategy/workflows.md) -> task.json:

* spec.md  (S1) -> ``objective`` (title + plan summary) and ``criteria`` (FR/NFR/SC lines, scenarios)
* plan.md  (S3) -> ``acceptance`` (the plan's "Acceptance Commands" plus any given on the command line;
                   at least one is required, so every draft ends in an independent verify step)
* tasks.md (S4) -> one ``agent`` step per open task, ``depends_on`` from phases, [P] markers and
                   explicit "(depends on Txxx)" notes; files named in a task become ``allowed_files``
* then the same verify / optional self-check / deliver tail ``hermeslab.workflows.build`` uses.

Mapped steps are marked ``from_decompose`` so the runner's existing "decomposition" approval gate
applies in plan and supervised modes: a written task list is reviewed exactly like a model-made one.
"""
from hermeslab.workflows import SELF_CHECK  # pure module: reuse the runtime's own self-check text

from . import contract

MAX_TITLE = 80


class MappingError(ValueError):
    pass


def _deps(tasks):
    """Dependency ids per task: phases are barriers, [P] tasks share the last sequential task."""
    by_phase, order = {}, []
    for t in tasks:
        if t.phase_index not in by_phase:
            by_phase[t.phase_index] = []
            order.append(t.phase_index)
        by_phase[t.phase_index].append(t)
    out, prev_phase_ids = {}, []
    for p in order:
        gate, seen = list(prev_phase_ids), []
        for t in by_phase[p]:
            deps = list(gate) if t.parallel else (seen[:] if seen else list(gate))
            deps += [d for d in t.depends_on if d not in deps]
            out[t.id] = deps
            seen.append(t.id)
            if not t.parallel:
                gate = [t.id]
        prev_phase_ids = seen
    return out


def _prune(deps):
    """Drop dependencies already implied through another dependency (keeps task.json readable)."""
    memo = {}

    def reach(x):
        if x not in memo:
            memo[x] = set()
            for d in deps.get(x, []):
                memo[x] |= {d} | reach(d)
        return memo[x]

    return {k: [d for d in v if not any(d in reach(o) for o in v if o != d)] for k, v in deps.items()}


def _title(t):
    text = t.description
    return text if len(text) <= MAX_TITLE else text[:MAX_TITLE - 1].rstrip() + "…"


def to_draft(feature, accept=(), mode="supervised", include_done=False, self_check=False,
             allow_unresolved=False, max_agent_turns=14, spec_prefix=""):
    if feature.placeholders:
        raise MappingError("unfilled template placeholders: " + "; ".join(feature.placeholders))
    if feature.unresolved and not allow_unresolved:
        raise MappingError("unresolved clarifications (run the clarify step first): " + "; ".join(feature.unresolved))
    open_tasks = [t for t in feature.tasks if include_done or not t.done]
    if not open_tasks:
        raise MappingError("tasks.md has no open tasks in the Spec Kit format '- [ ] T001 ...'")
    ids = [t.id for t in feature.tasks]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise MappingError(f"duplicate task ids: {dup}")
    known = set(ids)
    for t in feature.tasks:
        bad = [d for d in t.depends_on if d not in known]
        if bad:
            raise MappingError(f"{t.id} depends on unknown task(s) {bad}")

    deps = _deps(feature.tasks)
    earlier = set()
    for task in feature.tasks:
        for dependency in deps[task.id]:
            if dependency == task.id:
                raise MappingError(f"{task.id} depends on itself")
            if dependency not in earlier:
                raise MappingError(f"{task.id} depends on {dependency}, which comes later in tasks.md")
        earlier.add(task.id)
    deps = _prune(deps)
    done_ids = {t.id for t in feature.tasks if t.done and not include_done}
    sid = {t.id: t.id.lower() for t in feature.tasks}
    documents = f"{spec_prefix}/" if spec_prefix and spec_prefix != "." else ""
    steps = [contract.step("inspect", "Collect context", "inspect")]
    for t in open_tasks:
        # Completed tasks are already satisfied: depend on whatever they depended on instead.
        resolved, stack = [], list(deps[t.id])
        while stack:
            d = stack.pop(0)
            if d in done_ids:
                stack = deps[d] + stack
            elif sid[d] not in resolved:
                resolved.append(sid[d])
        story = f", story {t.story}" if t.story else ""
        files = f" Files named by the task: {', '.join(t.files)}." if t.files else ""
        instructions = (f"Spec Kit task {t.id} ({t.phase}{story}{', parallel-safe' if t.parallel else ''}): "
                        f"{t.description}.{files} Follow {documents}spec.md and {documents}plan.md in the workspace. "
                        "Change only what "
                        "this task needs and keep earlier tasks' work intact.")
        steps.append(contract.step(sid[t.id], _title(t), "agent", resolved or ["inspect"],
                                   instructions=instructions, from_decompose=True, allowed_files=t.files,
                                   speckit={"id": t.id, "phase": t.phase, "story": t.story,
                                            "parallel": t.parallel}))
    agent_ids = [s["id"] for s in steps if s["kind"] == "agent"]
    depended = {d for s in steps for d in s["depends_on"]}
    leaves = [i for i in agent_ids if i not in depended]
    last_agent = agent_ids[-1]

    commands = list(dict.fromkeys(list(feature.acceptance) + list(accept)))
    if not commands:  # code-changing work is only delivered through an independent verify step
        raise MappingError("no acceptance commands: add a '## Acceptance Commands' section to plan.md "
                           "or pass --accept")
    acceptance = [contract.acceptance_command(c) for c in commands]
    steps.append(contract.step("verify", "Run the acceptance commands", "verify", leaves, fixes=last_agent))
    last = ["verify"]
    if self_check:
        steps.append(contract.step("selfcheck", "Check every written requirement", "agent", last, self_check=True,
                                   max_attempts=1, outputs=["requirements.md", "spec_check.py"], instructions=SELF_CHECK))
        steps.append(contract.step("recheck", "Re-run acceptance and requirement checks", "verify", ["selfcheck"],
                                   fixes="selfcheck", spec_check=True))
        last = ["recheck"]
    steps.append(contract.step("deliver", "Package deliverables and patch", "deliver", last))

    criteria = [f"{rid}: {text}" for rid, text in feature.requirements] + feature.scenarios
    objective = feature.title + (f" — {feature.summary}" if feature.summary else "")
    draft = {"objective": objective, "workflow": "project", "mode": mode, "acceptance": acceptance,
             "criteria": criteria, "permissions": {"max_agent_turns": max_agent_turns}, "steps": steps,
             "source_format": "speckit", "speckit_tasks": len(feature.tasks),
             "speckit_open_tasks": len(open_tasks)}
    errors = contract.validate_draft(draft)
    if errors:
        raise MappingError("draft violates the task contract: " + "; ".join(errors))
    return draft


def _external(deps):
    d = deps.strip().lower()
    return bool(d) and not (d.startswith(("none", "n/a")) or "standard library" in d or d.startswith("stdlib"))


def assess_overhead(feature, context_tokens=65536, chars_per_token=4.0):
    """Lightweight-vs-comprehensive check (docs/strategy/workflows.md) and a prompt-budget estimate.

    Counts the signals the workflow guide lists that can be read from the documents. Time estimates and
    the presence of a user-facing interface are left to the reviewer.
    """
    files = sorted({f for t in feature.tasks for f in t.files})
    components = sorted({f.split("/")[0] for f in files if "/" in f})
    deps = feature.technical_context.get("Primary Dependencies", "")
    signals = {
        "more_than_3_files": len(files) > 3,
        "more_than_one_component": len(components) > 1,
        "new_external_dependency": _external(deps),
    }
    doc_chars = sum(feature.sizes.values())
    est_tokens = int(doc_chars / chars_per_token)
    return {"signals": signals, "signals_true": sum(signals.values()),
            "recommendation": "comprehensive" if sum(signals.values()) >= 2 else "lightweight-or-review",
            "files": files, "spec_doc_chars": doc_chars, "spec_doc_tokens_est": est_tokens,
            "context_tokens": context_tokens, "spec_doc_share_of_context": round(est_tokens / context_tokens, 4),
            "note": "token figure is chars/4, not a tokenizer count"}
