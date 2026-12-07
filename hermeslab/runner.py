"""Execute a task's step graph: route, run, verify, correct, escalate, gate, cancel, persist."""
import hashlib
import importlib.machinery
import importlib.util
import json
import re
import secrets
import shlex
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import psutil

from . import context, hermes, ownership, router, sandbox, session, tasks, verification
from .paths import TASKS, read_json, utc

PY_ALIASES = {"python", "python3", "py", "python.exe"}


# ---------------------------------------------------------------------------- helpers
def acceptance_commands(task):
    cmds = []
    for a in task["acceptance"]:
        argv = a["command"] if isinstance(a["command"], list) else shlex.split(a["command"], posix=True)
        if argv and argv[0].lower() in PY_ALIASES:
            argv = [sys.executable] + argv[1:]
        cmds.append(argv)
    return cmds


def ready_step(task):
    done = {s["id"] for s in task["steps"] if s["status"] in ("done", "skipped")}
    for s in task["steps"]:
        if s["status"] == "pending" and all(d in done for d in s["depends_on"]):
            return s
    return None


def gate(task, step):
    """Return a gate id if the mode requires approval before this step."""
    approved = set(task.get("approved_gates", []))
    if task["mode"] == "plan" and step["kind"] == "agent" and "plan" not in approved:
        return "plan"
    if task["mode"] in ("plan", "supervised") and step.get("from_decompose") and "decomposition" not in approved:
        return "decomposition"
    return None


def workspace(task):
    return Path(task["workspace"])


def hidden_dir(task):
    d = workspace(task) / context.HIDDEN
    d.mkdir(exist_ok=True)
    return d


def deliverables(task):
    return TASKS / task["id"] / "deliverables"


def step_dir(task, step):
    d = TASKS / task["id"] / "steps" / f"{step['id']}-{step['attempts']}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def criteria_text(task):
    lines = [f"- {c}" for c in task["criteria"]]
    lines += [f"- command passes: {' '.join(c)}" for c in acceptance_commands(task)]
    return "\n".join(lines) or "- the objective is met"


# ---------------------------------------------------------------------------- step kinds
def do_inspect(task, step, echo):
    ws = workspace(task)
    text, meta = context.collect(ws, task["objective"], contents_chars=0 if step.get("retrieve") else 30000)
    hits = []
    if step.get("retrieve"):
        hits = context.retrieve(ws, task["objective"])
        text += "\n\n## Retrieved passages\n" + "\n\n".join(
            f"### {h['path']} (chunk {h['chunk']}, score {h['score']})\n{h['text']}" for h in hits)
    (hidden_dir(task) / "context.md").write_text(text, encoding="utf-8")
    (deliverables(task) / "context.md").write_text(text, encoding="utf-8")
    return True, {**meta, "retrieved": len(hits), "context_chars": len(text)}


SPEC_CHECK = f"{context.HIDDEN}/spec_check.py"
# The agent writes its own spec check, so this is no trust boundary; independent_verify orders the path the other way.
SPEC_RUN = ("import os, runpy, sys; sys.path.insert(0, os.getcwd()); "
            f"runpy.run_path({SPEC_CHECK!r}, run_name='__main__')")


def spec_counts(text):
    m = re.findall(r"(\d+)\s*/\s*(\d+) requirements passed", text or "")
    return (int(m[-1][0]), int(m[-1][1])) if m else None


def stdlib_shadows(root):
    """Top-level names in a candidate copy that would import as a standard library module.

    The verifier puts the copy last on its import path, which protects names the standard library provides
    here. Names it lists but does not ship on this platform (pwd, grp, fcntl, posix on Windows) would still
    fall through to the copy, and pathlib imports some of them, so any such name is refused outright.
    """
    suffixes = sorted(importlib.machinery.all_suffixes(), key=len, reverse=True)
    found = set()
    for entry in Path(root).iterdir():
        if entry.is_file():
            suffix = next((suffix for suffix in suffixes if entry.name.endswith(suffix)), None)
            if suffix:
                name = entry.name.removesuffix(suffix)
                if name in sys.stdlib_module_names:
                    found.add(name)
            continue
        name = entry.name
        if not entry.is_dir() or name not in sys.stdlib_module_names:
            continue
        package = any((entry / ("__init__" + suffix)).is_file() for suffix in suffixes)
        if package or importlib.util.find_spec(name) is None:
            found.add(name)  # a plain folder only matters when no standard module of that name is installed
    return sorted(found)


def independent_verify(task, step, echo):
    pinned = tasks.verifier_path(task["id"])
    policy = task["independent_check"]
    expected = policy.get("sha256")
    check_format = policy.get("format")
    evidence = {"sha256": expected, "all_passed": False}
    if check_format not in (None, verification.FORMAT):
        return False, {**evidence, "reason": "unsupported reviewed verification format"}
    try:
        contents = pinned.read_bytes()
    except OSError:
        return False, {**evidence, "reason": "reviewed verifier is unavailable"}
    if hashlib.sha256(contents).hexdigest() != expected:
        return False, {**evidence, "reason": "reviewed verifier does not match its pinned digest"}
    receipt = step_dir(task, step)
    log_path = receipt / "independent.log"
    with TemporaryDirectory(prefix="candidate-", dir=receipt) as temporary:
        evaluation = Path(temporary)
        work = evaluation / "workspace"
        source = workspace(task)
        candidate = tasks.candidate_digest(source)
        tasks.copy_source(source, work)
        if tasks.candidate_digest(work) != candidate:
            return False, {**evidence, "reason": "verification copy differs from candidate bytes"}
        evidence["candidate_sha256"] = candidate
        shadows = stdlib_shadows(work)
        if shadows:
            return False, {**evidence, "reason": "candidate files are named like standard library modules: "
                           + ", ".join(shadows)}
        script = evaluation / "checks.py"
        script.write_bytes(contents)
        # The candidate copy goes last on the import path, and stdlib_shadows refused standard library names:
        # its own modules stay importable, but a candidate file cannot stand in for a standard library or
        # installed module the verifier imports. This does not contain a candidate module the verifier itself
        # imports: that code runs in the verifier's process and can end it with any exit status.
        command = ("import os, runpy, sys; sys.path.append(os.getcwd()); "
                   "path = sys.argv.pop(1); runpy.run_path(path, run_name='__main__')")
        structured = check_format == verification.FORMAT
        argv = [sys.executable, "-I", "-B", "-c", command, str(script)]
        if structured:
            proposed = evaluation / verification.RECEIPT
            challenge = secrets.token_hex(16)
            binding = tasks.verification_binding(task, step, candidate, challenge)
            argv = [sys.executable, "-I", "-B", str(Path(verification.__file__).resolve()),
                    str(script), str(proposed), json.dumps(binding)]
        options = {"verify_cleanup": True} if structured else {}
        result = sandbox.run(argv, cwd=work, timeout=300, log_path=log_path,
                             cancelled=lambda: tasks.cancel_requested(task["id"]), **options)
        if structured:
            record, digest = verification.read_receipt(proposed, binding)
            evidence.update(format=check_format, challenge=challenge, receipt_sha256=digest,
                            cleanup=result.get("cleanup"), timed_out=result.get("timed_out"),
                            cancelled=result.get("cancelled"))
            if record is not None:
                persisted = receipt / verification.RECEIPT
                proposed.replace(persisted)
                record, saved_digest = verification.read_receipt(persisted, binding)
                if saved_digest != digest:
                    record = None
            evidence["assertions"] = verification.counts(record) if record is not None else None
    try:
        unchanged = hashlib.sha256(pinned.read_bytes()).hexdigest() == expected
    except OSError:
        unchanged = False
    try:
        candidate_unchanged = tasks.candidate_digest(source) == candidate
    except (OSError, ValueError):
        candidate_unchanged = False
    confirmed = (verification.execution_passed(result) and verification.passed(record)) if structured else (
        result.get("returncode") == 0 and not result.get("timed_out") and not result.get("cancelled"))
    passed = unchanged and candidate_unchanged and confirmed
    reason = None
    if not unchanged:
        reason = "reviewed verifier changed during evaluation"
    elif not candidate_unchanged:
        reason = "candidate changed during verification"
    elif not confirmed:
        reason = verification.failure_reason(result, record) if structured else "independent requirements need review"
    echo(f"  reviewed requirement checks -> {'pass' if passed else 'review'}")
    return passed, {**evidence, "all_passed": passed, "reason": reason,
                    "log": log_path.name, "seconds": result["seconds"], "returncode": result["returncode"]}


def do_verify(task, step, echo):
    if step.get("independent_check"):
        return independent_verify(task, step, echo)
    results, ok = [], True
    cmds = acceptance_commands(task)
    if step.get("spec_check"):
        if not (workspace(task) / SPEC_CHECK).exists():
            return False, {"all_passed": False, "commands": [], "reason": f"{SPEC_CHECK} was not written",
                           "output_tail": f"{SPEC_CHECK} is missing; write it as instructed."}
        cmds = cmds + [[sys.executable, "-B", "-c", SPEC_RUN]]
    for i, argv in enumerate(cmds):
        r = sandbox.run(argv, cwd=workspace(task), timeout=300, log_path=step_dir(task, step) / f"verify-{i}.log",
                        cancelled=lambda: tasks.cancel_requested(task["id"]))
        results.append(r)
        passed = r.get("returncode") == 0 and not r["timed_out"]
        ok &= passed
        label = "requirement checks" if argv[-1] == SPEC_RUN else ' '.join(argv[1:] if argv[0] == sys.executable else argv)
        echo(f"  verify {label} -> {'pass' if passed else 'FAIL'} ({r['seconds']} s)")
    extra = {}
    if step.get("spec_check") and results:
        counts = spec_counts(results[-1].get("output_tail"))
        extra["requirements"] = {"passed": counts[0], "total": counts[1]} if counts else None
        if counts is None or counts[1] == 0:  # a check script that reports nothing proves nothing
            ok = False
            extra["reason"] = "requirement check did not report 'N/M requirements passed'"
    if step.get("informational"):
        return True, {"informational": True, "all_passed": ok, "commands": results}
    return ok, {"all_passed": ok, "commands": results, **extra}


def chat_prompt(task, step):
    ctx = (hidden_dir(task) / "context.md").read_text(encoding="utf-8") if (hidden_dir(task) / "context.md").exists() else ""
    ctx = ctx[:48000]
    system = ("You are a careful local engineering assistant. Use only the supplied context; never invent files, "
              "results or citations. Say plainly when the context is insufficient.")
    user = (f"Objective: {task['objective']}\n\nAcceptance criteria:\n{criteria_text(task)}\n\n"
            f"Instructions: {step.get('instructions', '')}\n\nContext:\n{ctx}")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def do_generate(task, step, echo):
    s = session.ready()
    messages = chat_prompt(task, step)
    text, usage, secs = session.chat(messages, max_tokens=1800)
    continued = 0
    while usage.get("finish_reason") == "length" and continued < 2:  # bounded continuation of a cut-off answer
        messages = messages + [{"role": "assistant", "content": text},
                               {"role": "user", "content": "Continue exactly where you stopped. Do not repeat text."}]
        more, usage, more_secs = session.chat(messages, max_tokens=1800)
        text, secs, continued = text + more, secs + more_secs, continued + 1
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    truncated = usage.get("finish_reason") == "length"
    if truncated:
        text += "\n\n> Note: output reached the generation limit and may be incomplete."
    out = deliverables(task) / step.get("output", f"{step['id']}.md")
    out.write_text(text + "\n", encoding="utf-8")
    ok = len(text) >= 200
    return ok, {"output": out.name, "chars": len(text), "usage": usage, "seconds": round(secs, 1),
                "continuations": continued, "truncated": truncated,
                "model_id": s["model_id"], "reason": None if ok else "output too short or empty"}


PLAN_SCHEMA = ('{"steps": [{"title": "short title", "kind": "agent" or "generate", "instructions": "what to do and '
               'how to check it", "depends_on": [indexes of earlier steps]}]}')


def parse_plan(text):
    m = re.search(r"\{.*\}", re.sub(r"<think>.*?</think>", "", text, flags=re.S), re.S)
    if not m:
        raise ValueError("no JSON object in the reply")
    plan = json.loads(m.group(0))
    steps = plan.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
        raise ValueError("steps must be a list of 1-8 items")
    for i, s in enumerate(steps):
        if s.get("kind") not in ("agent", "generate") or not s.get("title") or not s.get("instructions"):
            raise ValueError(f"step {i} needs title, instructions and kind agent|generate")
        deps = s.get("depends_on", [])
        if not isinstance(deps, list) or any(not isinstance(d, int) or not 0 <= d < i for d in deps):
            raise ValueError(f"step {i} depends_on must list earlier step indexes")
    return steps


def do_decompose(task, step, echo):
    messages = chat_prompt(task, {**step, "instructions": (
        "Decompose the objective into at most 6 concrete, verifiable steps in dependency order. Use kind 'agent' for "
        "steps that inspect, run or change files in the project and 'generate' for writing documents. Reply with "
        f"JSON only, exactly this shape: {PLAN_SCHEMA}")})
    errors = []
    for attempt in range(2):
        text, usage, secs = session.chat(messages, max_tokens=1500, temperature=0.1)
        try:
            plan = parse_plan(text)
            break
        except (ValueError, json.JSONDecodeError) as e:
            errors.append(str(e))
            messages += [{"role": "assistant", "content": text},
                         {"role": "user", "content": f"That was not valid ({e}). Reply with the JSON only."}]
    else:
        plan = [{"title": "Carry out the objective", "kind": "agent", "instructions": task["objective"], "depends_on": []}]
        errors.append("fell back to a single agent step")
    md = [f"# Plan: {task['objective']}", ""] + [
        f"{i + 1}. **{s['title']}** ({s['kind']}{', after ' + ', '.join(str(d + 1) for d in s.get('depends_on', [])) if s.get('depends_on') else ''})"
        f"\n   {s['instructions']}" for i, s in enumerate(plan)]
    (deliverables(task) / step.get("output", "plan.md")).write_text("\n".join(md) + "\n", encoding="utf-8")
    (deliverables(task) / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    if step.get("execute"):
        insert_plan(task, step, plan)
    return True, {"steps": len(plan), "parse_errors": errors}


def insert_plan(task, step, plan):
    idx = next(i for i, s in enumerate(task["steps"]) if s["id"] == step["id"])
    new = []
    for i, p in enumerate(plan):
        if p.get("depends_on"):
            deps = [f"d{d + 1}" for d in p["depends_on"]]
        else:
            deps = [step["id"]] if i == 0 else [f"d{i}"]  # no stated dependency: run after the previous step
        new.append({"id": f"d{i + 1}", "title": p["title"], "kind": p["kind"], "depends_on": deps,
                    "instructions": p["instructions"], "status": "pending", "attempts": 0, "max_attempts": 2,
                    "model": None, "route_reason": None, "started": None, "finished": None, "result": None,
                    "from_decompose": True, "output": f"{p['title'][:40]}.md".replace("/", "-")})
    new_ids = [s["id"] for s in new]
    last_agent = next((s["id"] for s in reversed(new) if s["kind"] == "agent"), None)
    for s in task["steps"][idx + 1:]:
        if step["id"] in s["depends_on"]:  # later fixed steps wait for every stage
            s["depends_on"] = [d for d in s["depends_on"] if d != step["id"]] + new_ids
        if s["kind"] == "verify" and last_agent and not s.get("independent_check"):
            s["fixes"] = last_agent
    task["steps"][idx + 1:idx + 1] = new


def agent_prompt(task, step, feedback=None):
    turns = task["permissions"]["max_agent_turns"]
    cmds = acceptance_commands(task)
    verify = "; ".join('"' + '" "'.join(c) + '"' if c[0] == sys.executable else " ".join(c) for c in cmds) or \
        "the project's own tests if it has any"
    prior = ""
    done = [s for s in task["steps"] if s["status"] == "done" and s["kind"] in ("agent", "generate") and s["id"] != step["id"]]
    if done:
        prior = "Earlier steps already completed: " + "; ".join(s["title"] for s in done) + ". "
    if step.get("self_check"):
        text = (
            f"You are working in a disposable copy of a project (the current directory); only change files inside it. "
            f"Objective: {task['objective']}\nAcceptance criteria:\n{criteria_text(task)}\n"
            f"{step['instructions']}\n"
            f"Project context is in .hermeslab/context.md. Start spec_check.py with "
            f"`import os, sys; sys.path.insert(0, os.getcwd())` and run it from the project folder with "
            f"\"{Path(sys.executable).as_posix()}\" -B .hermeslab/spec_check.py. Acceptance commands: {verify}. "
            f"You have at most {turns} tool calls; plan for about {max(5, turns // 2)}. When both pass, stop calling "
            f"tools and reply with the summary. Observe all tool safety and approval rules.")
        if feedback:
            text += (f"\n\nThe independent re-run did not pass. Fix the cause (code or a check that misreads the "
                     f"spec). Output:\n{feedback[-2500:]}")
        return text
    text = (
        f"You are working in a disposable copy of a project (the current directory); only change files inside it. "
        f"Objective: {task['objective']} "
        f"This step: {step['title']}. {step.get('instructions', '')} {prior}"
        f"Acceptance criteria:\n{criteria_text(task)}\n"
        f"Project context is in .hermeslab/context.md (read it first, in the same command as listing the files you need). "
        f"You have at most {turns} tool calls; plan for about {max(4, turns // 2)}: inspect in one command, write each "
        f"file with its complete content in one command, then verify with: {verify}. "
        f"Use \"{Path(sys.executable).as_posix()}\" for Python. Do not write scratch or probe scripts and never edit tests "
        f"unless the objective asks for it. As soon as verification passes, stop calling tools and reply with a short "
        f"summary of the files changed and the result. Observe all tool safety and approval rules.")
    if feedback:
        text += f"\n\nA previous attempt did not pass verification. Fix the cause. Verification output:\n{feedback[-2500:]}"
    return text


def do_agent(task, step, echo):
    s = session.ready()
    feedback = step.pop("feedback", None)
    if step.get("self_check"):  # keep the pre-check state so review (and evaluation) can see what the check changed
        pre = TASKS / task["id"] / "pre-selfcheck"
        if not pre.exists():
            shutil.copytree(workspace(task), pre, ignore=shutil.ignore_patterns("__pycache__", context.HIDDEN))
    out = hermes.run_agent(agent_prompt(task, step, feedback), s, workspace(task), step_dir(task, step),
                           max_turns=task["permissions"]["max_agent_turns"],
                           cancelled=lambda: tasks.cancel_requested(task["id"]))
    final = out.pop("final", None)
    if final:
        (step_dir(task, step) / "final.md").write_text(final, encoding="utf-8")
    ok = out["returncode"] == 0 and not out["timed_out"] and not out["cancelled"]
    if step.get("self_check"):  # the deterministic re-run judges this step; a used-up turn budget is not failure
        ok = not out["timed_out"] and not out["cancelled"]
    for name in step.get("outputs") or ([step["output"]] if step.get("output") else []):
        src = hidden_dir(task) / name
        if src.exists():
            (deliverables(task) / name).write_text(src.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
        else:
            ok = False
            out["reason"] = f"agent did not write .hermeslab/{name}"
    out["summary"] = (final or "")[:1500]
    return ok, out


def do_deliver(task, step, echo):
    base = TASKS / task["id"] / "baseline"
    if task.get("independent_check") and not tasks.reviewed_candidate_matches(task):
        return False, {"reason": "candidate or verifier changed after independent verification"}
    patch, changed = context.diff(base, workspace(task))
    if task.get("independent_check") and not tasks.reviewed_candidate_matches(task):
        return False, {"reason": "candidate or verifier changed while preparing delivery"}
    d = deliverables(task)
    (d / "changes.patch").write_text(patch, encoding="utf-8")
    (d / "changed-files.json").write_text(json.dumps(changed, indent=2), encoding="utf-8")
    verify = [s for s in task["steps"] if s["kind"] == "verify" and not s.get("informational")]
    lines = [f"# Task {task['id']}", "", f"Objective: {task['objective']}", f"Workflow: {task['workflow']}, mode {task['mode']}",
             "", "## Steps"]
    for s in task["steps"]:
        lines.append(f"- {s['id']} {s['title']}: {s['status']} (model {s.get('model') or '-'}, attempts {s['attempts']})")
    lines += ["", "## Verification"]
    for s in verify:
        proof = s.get("result") or {}
        if s.get("independent_check") and proof.get("format") == verification.FORMAT:
            counts = proof["assertions"]
            lines.append(f"- {s['id']}: {counts['passed']}/{counts['collected']} independent checks passed")
        elif s["status"] == "done":
            lines.append(f"- {s['id']}: command checks completed; requirement claims are unverified")
        else:
            lines.append(f"- {s['id']}: {s['status']}")
    if not verify:
        lines.append("- No acceptance evidence. Requirement claims are unverified.")
    sc = next((s for s in task["steps"] if s.get("spec_check")), None)
    pre = TASKS / task["id"] / "pre-selfcheck"
    if sc:
        req = (sc.get("result") or {}).get("requirements")
        warn = (sc.get("result") or {}).get("warning")
        lines += ["", "## Requirement self-check"]
        if warn:
            lines += [f"- WARNING: {warn['reason']}. The self-check's changes were discarded and the code verified "
                      f"before it is delivered" + ("" if warn["restored_pre_selfcheck"] else " (no saved state found)") + ".",
                      "- Unresolved model-written checks (may be wrong checks or real gaps; review against the spec):"]
            lines += [f"  - {u}" for u in warn["unresolved"]] or ["  - (none reported)"]
        lines += [
                  f"- {req['passed']}/{req['total']} written requirements passed the agent's own checks "
                  f"(see requirements.md and spec_check.py; the checks are model-written, review them)"
                  if req else f"- {sc['status']}: no requirement count recorded"]
        if pre.exists():
            sc_patch, sc_changed = context.diff(pre, workspace(task))
            (d / "selfcheck-changes.patch").write_text(sc_patch, encoding="utf-8")
            lines += [f"- files the self-check changed: {', '.join(c['path'] for c in sc_changed) or 'none'}"]
    lines += ["", "## Changed files (in the task workspace; the source folder is untouched)"]
    lines += [f"- {c['status']}: {c['path']}" for c in changed] or ["- none"]
    if task.get("source") and changed:
        lines += ["", f"Review `changes.patch`, then apply with: hermeslab task apply {task['id']}"]
    (d / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True, {"changed_files": len(changed), "patch_bytes": len(patch.encode())}


KINDS = {"inspect": do_inspect, "verify": do_verify, "generate": do_generate, "decompose": do_decompose,
         "agent": do_agent, "deliver": do_deliver}


# ---------------------------------------------------------------------------- correction
def restore_pre_selfcheck(task):
    """Put the workspace back to the verified state saved before the self-check (keeps .hermeslab evidence)."""
    pre, ws = TASKS / task["id"] / "pre-selfcheck", workspace(task)
    if not pre.exists():
        return False
    for child in ws.iterdir():
        if child.name == context.HIDDEN:
            continue
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    shutil.copytree(pre, ws, dirs_exist_ok=True)
    return True


def selfcheck_fallback(task, step, echo):
    """The self-check could not reach a consistent state: keep the verified pre-check code, report warnings."""
    res = step.get("result") or {}
    fails = [ln for c in res.get("commands", []) for ln in (c.get("output_tail") or "").splitlines()
             if ln.startswith("REQ ") and " FAIL" in ln]
    reason = res.get("reason") or ("requirement checks failed" if fails else "self-check did not complete")
    restored = restore_pre_selfcheck(task)
    warning = {"reason": reason, "unresolved": fails[:20], "restored_pre_selfcheck": restored}
    for s in task["steps"]:
        if s.get("self_check") or s.get("spec_check"):
            s["status"] = "done"
            s["result"] = {**(s.get("result") or {}), "warning": warning}
    task.setdefault("warnings", []).append(f"self-check: {reason}; changes discarded, verified pre-check code kept"
                                           + (f"; unresolved: {'; '.join(fails[:5])}" if fails else ""))
    tasks.event(task, step["id"], "selfcheck-warning", warning)
    echo(f"  self-check unresolved ({reason}); kept the verified pre-check code, reported as a warning")
    return True


def on_failure(task, step, echo):
    """Bounded correction, then escalation, then explicit review. Returns True to keep running."""
    if step.get("self_check"):  # agent step itself failed (no files, timeout): nothing to keep
        return selfcheck_fallback(task, step, echo)
    if step.get("spec_check"):
        sc = next((s for s in task["steps"] if s.get("self_check")), None)
        if sc is None or sc["attempts"] >= sc["max_attempts"]:
            return selfcheck_fallback(task, step, echo)
    if step["kind"] == "verify" and step.get("fixes") and not step.get("independent_check"):
        target = next((s for s in task["steps"] if s["id"] == step["fixes"]), None)
        if target and target["attempts"] < target["max_attempts"]:
            res = step["result"] or {}
            tail = "\n".join([c.get("output_tail", "") for c in res.get("commands", [])]
                             + [x for x in (res.get("reason"), res.get("output_tail")) if x])
            target.update(status="pending", feedback=tail)
            step.update(status="pending")
            tasks.event(task, step["id"], "correction", f"re-running {target['id']} with verification feedback "
                                                        f"(attempt {target['attempts'] + 1}/{target['max_attempts']})")
            echo(f"  correction: re-running {target['id']} with the failing output")
            return True
    if step["kind"] in ("agent", "generate", "decompose") and step["attempts"] < step["max_attempts"]:
        up = router.escalate(step.get("model"))
        if up:
            step.update(status="pending", model_override=up)
            tasks.event(task, step["id"], "escalation", f"{step['model']} -> {up}")
            echo(f"  escalating {step['id']}: {step['model']} -> {up}")
            return True
        if step["kind"] != "agent":
            step.update(status="pending")
            tasks.event(task, step["id"], "retry", f"attempt {step['attempts'] + 1}")
            return True
    task["status"] = "needs-review"
    task["error"] = f"step {step['id']} failed after {step['attempts']} attempt(s); see steps/ and events.jsonl"
    tasks.event(task, step["id"], "needs-review", task["error"])
    return False


# ---------------------------------------------------------------------------- main loop
def _finish_owned_session(launched, echo):
    if not launched:
        return {"status": "no owned session to stop"}
    active = session.current()
    if not active or active.get("daemon") not in launched:
        return {"status": "owned session state unavailable", "ok": False}
    try:
        if active["status"] == "ready":
            final = session.stop_if_unattached(active, echo=echo)
        else:
            final = session.stop(expected=active, echo=echo)
        if not final:
            return {"status": "stop deferred", "ok": False}
        receipt_path = Path(final["receipt_dir"]) / "receipt.json"
        receipt = read_json(receipt_path, {})
        return {"status": final["status"], "receipt": str(receipt_path), "reason": final.get("reason"),
                "ok": receipt.get("cleanup_ok") is True and receipt.get("lease_released") is True,
                "abort": receipt.get("abort")}
    except (OSError, RuntimeError, KeyError, KeyboardInterrupt) as e:
        return {"status": "cleanup unverified", "ok": False, "error": repr(e)}


def run(task_id, echo=print, stop_session_after=False):
    task = tasks.load(task_id)
    if task["status"] in tasks.TERMINAL:
        echo(f"task {task_id} is already {task['status']}")
        return task
    tasks.claim(task)
    task["status"] = "running"
    tasks.save(task)
    tasks.event(task, None, "running", None)
    launched = []

    def remember_launch(pid):
        try:
            launched.append(ownership.identity(psutil.Process(pid)))
        except psutil.NoSuchProcess:
            pass  # daemon failed before it could be used

    session_options = (dict(on_spawn=remember_launch, can_replace=lambda s: s.get("daemon") in launched)
                       if stop_session_after else {})
    try:
        while True:
            if tasks.cancel_requested(task_id):
                task["status"] = "cancelled"
                tasks.event(task, None, "cancelled", None)
                break
            step = ready_step(task)
            if step is None:
                pending = [s for s in task["steps"] if s["status"] not in ("done", "skipped")]
                if pending:
                    task["status"] = "needs-review"
                    task["error"] = f"blocked steps: {[s['id'] for s in pending]}"
                else:
                    task["status"] = "done"
                    structured = (task.get("independent_check") or {}).get("format") == verification.FORMAT
                    verified = structured and tasks.reviewed_candidate_matches(task)
                    if structured and not verified:
                        task.update(status="needs-review", error="independent evidence is unavailable at settlement")
                    task["result"] = {"deliverables": str(deliverables(task)),
                                      "verified": verified,
                                      "warnings": task.get("warnings", [])}
                tasks.event(task, None, task["status"], task.get("error"))
                break
            g = gate(task, step)
            if g:
                task["status"] = "awaiting-approval"
                task["awaiting_gate"] = g
                tasks.event(task, step["id"], "awaiting-approval", f"gate '{g}': review deliverables, then: "
                                                                   f"hermeslab task approve {task_id}")
                echo(f"awaiting approval ({g}) before step {step['id']}; review {deliverables(task)} then "
                     f"run: hermeslab task approve {task_id}")
                break
            loaded = session.ready()
            prompt_chars = len(json.dumps(chat_prompt(task, step))) if step["kind"] == "generate" else 0
            model, why = router.route(step, task, loaded=loaded, prompt_chars=prompt_chars)
            step["model"], step["route_reason"] = model, why
            if model is None:
                step["status"] = "failed"
                step["result"] = {"reason": why}
                task["status"] = "needs-review"
                task["error"] = f"cannot route step {step['id']}: {why}"
                tasks.event(task, step["id"], "blocked", why)
                break
            if model != "deterministic":
                session.ensure(model, context=65536, echo=lambda m: echo("  " + m), adapt=True, **session_options)
            step.update(status="running", started=utc(), attempts=step["attempts"] + 1)
            tasks.save(task)
            tasks.event(task, step["id"], "start", {"model": model, "why": why, "attempt": step["attempts"]})
            echo(f"[{step['id']}] {step['title']} -> {model} ({why})")
            try:
                ok, result = KINDS[step["kind"]](task, step, echo)
            except Exception as e:  # noqa: BLE001 - recorded, then handled as a step failure
                ok, result = False, {"error": repr(e)}
            if tasks.cancel_requested(task_id):
                step.update(status="pending", result=result)
                continue
            step.update(status="done" if ok else "failed", finished=utc(), result=result)
            tasks.event(task, step["id"], "done" if ok else "failed",
                        {k: v for k, v in (result or {}).items() if k in ("reason", "error", "all_passed", "returncode",
                                                                         "seconds", "tool_call_count", "chars")})
            tasks.save(task)
            if not ok and not on_failure(task, step, echo):
                break
            tasks.save(task)
    except KeyboardInterrupt:
        task["status"] = "interrupted"
        tasks.event(task, None, "interrupted", "keyboard interrupt; resume with hermeslab task resume")
    except Exception as e:  # noqa: BLE001
        task["status"] = "failed"
        task["error"] = repr(e)
        tasks.event(task, None, "failed", repr(e))
    finally:
        for s in task["steps"]:
            if s["status"] == "running":
                s["status"] = "pending"
        if stop_session_after:
            task["session_cleanup"] = _finish_owned_session(launched, echo)
            tasks.event(task, None, "session-cleanup", task["session_cleanup"])
            if (task["status"] == "done" and task["result"]["verified"]
                    and task["session_cleanup"].get("ok") is False):
                task.update(status="needs-review", error="owned session cleanup is unverified")
                task["result"]["verified"] = False
                tasks.event(task, None, "needs-review", task["error"])
        task["runner"] = None
        tasks.save(task)
    echo(f"task {task_id}: {task['status']}" + (f" - {task['error']}" if task.get("error") else ""))
    return task
