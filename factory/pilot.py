"""Software factory pilot support: prepare the held-out starting project and score a finished task.

Both functions are offline and standard library only. ``scorecard`` only *reads* a task folder
(``state/tasks/<id>/task.json`` and ``events.jsonl``); it never writes state, runs commands or starts engines.
The held-out acceptance checker is never copied into the prepared project.
"""
import datetime
import json
import re
import shutil
from pathlib import Path

from . import blueprint

PILOTS = Path(__file__).resolve().parents[1] / "benchmarks" / "factory-pilot"
TEMPLATES = Path(__file__).resolve().parent / "templates"
MODEL_KINDS = ("agent", "generate", "decompose")
HIDDEN_SCORE = re.compile(r"^(\d+)/(\d+) checks passed\s*$", re.M)


class PilotError(ValueError):
    pass


def pilot_dir(name):
    d = PILOTS / name
    if not (d / "pilot.json").is_file():
        raise PilotError(f"unknown pilot {name!r}")
    return d


def prepare(name, dest):
    """Render the pilot's blueprint into ``dest`` and add the public requirements. Returns the file list."""
    meta = json.loads((pilot_dir(name) / "pilot.json").read_text(encoding="utf-8"))
    dest = Path(dest).resolve()
    if dest == PILOTS.parents[1] or PILOTS.parents[1] in dest.parents:
        raise PilotError("prepare the pilot outside the Athena repository so the workspace cannot reach "
                         "the held-out checks by relative path")
    start = meta["start"]
    written = blueprint.render(start["blueprint"], dest, name=start["name"], description=start["description"])
    copies = [(pilot_dir(name) / public, dest / public) for public in meta["public_files"]]
    folder = meta.get("spec_templates")
    if folder:  # the lightweight Spec Kit-layout templates the agent fills in for stages 2-4
        copies += [(p, dest / folder / p.name) for p in sorted(TEMPLATES.glob("*.md"))]
    for source, target in copies:
        if target.exists():
            raise PilotError(f"{target.relative_to(dest).as_posix()} would overwrite a blueprint file")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        written.append(target)
    return written


def _time(text):
    return datetime.datetime.fromisoformat(text)


def _seconds(a, b):
    return max(0.0, (_time(b) - _time(a)).total_seconds())


def _events(folder):
    path = folder / "events.jsonl"
    if not path.is_file():
        return []
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise PilotError(f"events.jsonl line {n} is not JSON: {e}") from None
    return out


def _hidden_score(folder, step_id):
    """Find the reviewed verifier's 'N/M checks passed' line in its latest step log, if any."""
    logs = sorted((folder / "steps").glob(f"{step_id}-*/independent.log"),
                  key=lambda p: int(p.parent.name.rsplit("-", 1)[1]) if p.parent.name.rsplit("-", 1)[1].isdigit() else 0)
    if not logs:
        return None
    found = HIDDEN_SCORE.findall(logs[-1].read_text(encoding="utf-8", errors="replace"))
    return {"passed": int(found[-1][0]), "total": int(found[-1][1])} if found else None


def scorecard(task_folder, operator_log=None):
    """Summarise one task for the pilot report: verified completion, time, interventions and failures.

    ``operator_log`` is an optional JSON list of ``{"utc", "kind", "note"}`` entries the operator keeps for
    manual actions the runtime cannot see (edits, restarts, environment fixes).
    """
    folder = Path(task_folder)
    try:
        task = json.loads((folder / "task.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise PilotError(f"cannot read {folder / 'task.json'}: {e}") from None
    events = _events(folder)
    kinds = {s["id"]: s["kind"] for s in task["steps"]}
    durations, open_attempts, waits, open_wait = {}, {}, 0.0, None
    counts = {k: 0 for k in ("approved", "correction", "escalation", "retry", "interrupted", "cancelled",
                             "needs-review", "blocked")}
    failed_attempts, runs = [], 0
    for e in events:
        name, step = e.get("event"), e.get("step")
        if name == "running":
            runs += 1
        if name in counts:
            counts[name] += 1
        if name == "start" and step:
            open_attempts[step] = e["utc"]
        elif name in ("done", "failed") and step and step in open_attempts:
            kind = kinds.get(step, "unknown")
            durations[kind] = durations.get(kind, 0.0) + _seconds(open_attempts.pop(step), e["utc"])
            if name == "failed":
                detail = e.get("detail") or {}
                failed_attempts.append({"step": step, "utc": e["utc"],
                                        "reason": detail.get("reason") or detail.get("error")})
        elif name == "awaiting-approval":
            open_wait = e["utc"]
        elif name == "approved" and open_wait:
            waits += _seconds(open_wait, e["utc"])
            open_wait = None
    manual = []
    if operator_log:
        manual = json.loads(Path(operator_log).read_text(encoding="utf-8"))
        if not isinstance(manual, list) or not all(isinstance(m, dict) and m.get("kind") for m in manual):
            raise PilotError("operator log must be a JSON list of objects with a 'kind'")
    verify = [s for s in task["steps"] if s["kind"] == "verify"]
    independent = next((s for s in verify if s.get("independent_check")), None)
    proof = (independent or {}).get("result") or {}
    visible_ok = all(s["status"] == "done" for s in verify if not s.get("independent_check"))
    independent_ok = bool(independent) and independent["status"] == "done" and proof.get("all_passed") is True
    changed = folder / "deliverables" / "changed-files.json"
    try:
        changed_files = json.loads(changed.read_text(encoding="utf-8")) if changed.is_file() else None
    except json.JSONDecodeError:
        changed_files = None
    wall = _seconds(events[0]["utc"], events[-1]["utc"]) if len(events) > 1 else 0.0
    return {
        "task": task["id"], "objective": task["objective"], "workflow": task["workflow"], "mode": task["mode"],
        "status": task["status"],
        "verified_completion": task["status"] == "done" and visible_ok and independent_ok,
        "visible_acceptance_passed": visible_ok and bool(verify),
        "independent_check": {"present": independent is not None, "passed": independent_ok,
                              "verifier_sha256": proof.get("sha256"), "candidate_sha256": proof.get("candidate_sha256"),
                              "score": _hidden_score(folder, independent["id"]) if independent else None},
        "time_seconds": {"wall": round(wall, 1), "waiting_for_approval": round(waits, 1),
                         "model_steps": round(sum(v for k, v in durations.items() if k in MODEL_KINDS), 1),
                         "by_kind": {k: round(v, 1) for k, v in sorted(durations.items())}},
        "steps": {"total": len(task["steps"]), "done": sum(s["status"] == "done" for s in task["steps"]),
                  "attempts": sum(s.get("attempts", 0) for s in task["steps"])},
        "interventions": {"approvals": counts["approved"], "runner_starts": runs, "manual": len(manual),
                          "manual_log": manual,
                          "total": counts["approved"] + max(0, runs - 1 - counts["approved"]) + len(manual)},
        "failures": {"failed_attempts": failed_attempts, "corrections": counts["correction"],
                     "escalations": counts["escalation"], "retries": counts["retry"],
                     "interruptions": counts["interrupted"], "cancellations": counts["cancelled"],
                     "blocked": counts["blocked"]},
        "changed_files": changed_files,
        "note": "time is from runtime event timestamps (1 s resolution); the hidden score comes from the "
                "reviewed verifier's own log and is not shown to the agent",
    }


def combined(task_folders, operator_log=None):
    """Scorecards for every task of one pilot run (for example spec authoring, then the build) plus totals.

    The run counts as verified only when its last task is a verified completion.
    """
    if not task_folders:
        raise PilotError("give at least one task folder")
    cards = [scorecard(f) for f in task_folders]
    manual = scorecard(task_folders[-1], operator_log)["interventions"]["manual_log"] if operator_log else []
    totals = {
        "tasks": len(cards),
        "verified_completion": cards[-1]["verified_completion"],
        "hidden_score": cards[-1]["independent_check"]["score"],
        "wall_seconds": round(sum(c["time_seconds"]["wall"] for c in cards), 1),
        "waiting_for_approval_seconds": round(sum(c["time_seconds"]["waiting_for_approval"] for c in cards), 1),
        "model_step_seconds": round(sum(c["time_seconds"]["model_steps"] for c in cards), 1),
        "approvals": sum(c["interventions"]["approvals"] for c in cards),
        "manual_interventions": len(manual),
        "interventions": sum(c["interventions"]["total"] - c["interventions"]["manual"] for c in cards) + len(manual),
        "failed_attempts": sum(len(c["failures"]["failed_attempts"]) for c in cards),
        "corrections": sum(c["failures"]["corrections"] for c in cards),
        "escalations": sum(c["failures"]["escalations"] for c in cards),
        "interruptions": sum(c["failures"]["interruptions"] for c in cards),
    }
    return {"totals": totals, "manual_log": manual, "tasks": cards}
