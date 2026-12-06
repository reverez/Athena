"""Software factory pilot support: prepare the held-out starting project and score a finished run.

Offline and standard library only. The scorecard only *reads* task folders (``task.json``, ``events.jsonl``,
the workspace, baseline and deliverables) and the pinned verifier; it never writes state, runs commands or
starts engines. The held-out acceptance checker is never copied into the prepared project.

Evidence levels for the reviewed verifier (``independent_check.evidence``):
  reverified  - the step passed, its proof is well formed, and the pinned verifier and the task workspace
                still hash to the digests the proof recorded (checked now, by this report);
  recorded    - the proof claims a pass but the pinned verifier could not be read, so it was not rechecked;
  stale       - a digest no longer matches (verifier or candidate changed after verification);
  malformed   - the proof is missing fields or has the wrong types;
  failed      - the reviewed verifier did not pass;
  absent      - the task has no reviewed verifier.
Only ``reverified`` counts as a verified completion. The hidden score is copied from the verifier's own log and
is reported as recorded, separately from that judgement.

Times come from event timestamps. A task whose events are missing, fewer than two, unparsable or out of order
has no timing evidence, and its times are reported as ``"unavailable"``, never as 0.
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
UNAVAILABLE = "unavailable"
DEFAULT_SPEC_FOLDER = "specs/001-stockroom"
SPEC_DOCUMENTS = ("spec.md", "plan.md", "tasks.md")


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
    value = _parse_time(text)
    if value is None:
        raise PilotError(f"not a timestamp: {text!r}")
    return value


def _parse_time(text):
    if not isinstance(text, str):
        return None
    try:
        value = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=datetime.timezone.utc)  # runtime writes UTC


def _timing_available(events):
    """True only when there are a start and an end event and every timestamp parses, in order."""
    times = [_parse_time(e.get("utc")) for e in events]
    if len(times) < 2 or any(x is None for x in times):
        return False
    return all(a <= b for a, b in zip(times, times[1:]))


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


SHA256 = re.compile(r"[0-9a-f]{64}")


def _load_task(folder):
    try:
        task = json.loads((folder / "task.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise PilotError(f"cannot read {folder / 'task.json'}: {e}") from None
    if not isinstance(task, dict) or not isinstance(task.get("steps"), list) or "id" not in task:
        raise PilotError(f"{folder / 'task.json'} is not a task record")
    return task


def _sha256_file(path):
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _verifier_candidates(task, folder, verifier):
    if verifier:
        return [Path(verifier)]
    out = []
    try:
        from hermeslab import tasks as runtime_tasks

        out.append(Path(runtime_tasks.verifier_path(task["id"])))
    except Exception:  # noqa: BLE001 - an unconfigured runtime only means the default location is unknown
        pass
    out.append(folder / "verifier" / "checks.py")  # tasks created before the held-out move
    return out


def _evidence(task, folder, verifier=None):
    """Classify the reviewed-verifier proof; recompute both digests rather than trusting recorded booleans."""
    steps = [s for s in task["steps"] if isinstance(s, dict) and s.get("independent_check")]
    pinned = (task.get("independent_check") or {}).get("sha256") if isinstance(task.get("independent_check"), dict) else None
    out = {"present": bool(steps), "evidence": "absent", "reason": None, "verifier_sha256": pinned,
           "candidate_sha256": None, "verifier_path_checked": None}
    if not steps:
        return out
    if len(steps) != 1:
        return {**out, "evidence": "malformed", "reason": "more than one reviewed-verifier step"}
    step, proof = steps[0], steps[0].get("result")
    if step.get("status") != "done":
        return {**out, "evidence": "failed", "reason": f"reviewed verifier step is {step.get('status')}"}
    if not isinstance(proof, dict):
        return {**out, "evidence": "malformed", "reason": "no proof recorded"}
    candidate = proof.get("candidate_sha256")
    out["candidate_sha256"] = candidate
    if proof.get("all_passed") is not True:
        return {**out, "evidence": "malformed", "reason": "step done but all_passed is not true"}
    if not (isinstance(pinned, str) and SHA256.fullmatch(pinned) and proof.get("sha256") == pinned
            and isinstance(candidate, str) and SHA256.fullmatch(candidate)):
        return {**out, "evidence": "malformed", "reason": "proof digests missing, malformed or not the pinned digest"}
    for path in _verifier_candidates(task, folder, verifier):
        if path.is_file():
            out["verifier_path_checked"] = str(path)
            if _sha256_file(path) != pinned:
                return {**out, "evidence": "stale", "reason": "pinned verifier no longer matches its digest"}
            break
    else:
        return {**out, "evidence": "recorded", "reason": "pinned verifier not found; proof not rechecked"}
    workspace = folder / "workspace"
    try:
        from hermeslab.tasks import candidate_digest

        current = candidate_digest(workspace) if workspace.is_dir() else None
    except (OSError, ValueError) as e:
        return {**out, "evidence": "stale", "reason": f"candidate cannot be hashed: {e}"}
    if current != candidate:
        return {**out, "evidence": "stale", "reason": "candidate changed after verification" if current
                else "task workspace missing"}
    return {**out, "evidence": "reverified"}


def scorecard(task_folder, operator_log=None, verifier=None):
    """Summarise one task: completion, evidence, time, interventions and failures.

    ``operator_log`` is an optional JSON list of ``{"utc", "kind", "note"}`` entries the operator keeps for
    manual actions the runtime cannot see (edits, restarts, applies, environment fixes).
    """
    folder = Path(task_folder)
    task = _load_task(folder)
    events = _events(folder)
    kinds = {s["id"]: s["kind"] for s in task["steps"]}
    durations, open_attempts, waits, open_wait = {}, {}, 0.0, None
    counts = {k: 0 for k in ("approved", "correction", "escalation", "retry", "interrupted", "cancelled",
                             "needs-review", "blocked")}
    failed_attempts, runs = [], 0
    timed = _timing_available(events)
    for e in events:
        name, step = e.get("event"), e.get("step")
        if name == "running":
            runs += 1
        if name in counts:
            counts[name] += 1
        if name == "start" and step:
            open_attempts[step] = e.get("utc")
        elif name in ("done", "failed") and step and step in open_attempts:
            kind, started = kinds.get(step, "unknown"), open_attempts.pop(step)
            if timed:
                durations[kind] = durations.get(kind, 0.0) + _seconds(started, e["utc"])
            if name == "failed":
                detail = e.get("detail") if isinstance(e.get("detail"), dict) else {}
                failed_attempts.append({"step": step, "utc": e.get("utc"),
                                        "reason": detail.get("reason") or detail.get("error")})
        elif name == "awaiting-approval":
            open_wait = e.get("utc")
        elif name == "approved" and open_wait:
            if timed:
                waits += _seconds(open_wait, e["utc"])
            open_wait = None
    manual = _operator_log(operator_log)
    verify = [s for s in task["steps"] if s["kind"] == "verify" and not s.get("independent_check")]
    visible_ok = bool(verify) and all(s["status"] == "done" for s in verify)
    evidence = _evidence(task, folder, verifier)
    independent = next((s for s in task["steps"] if s.get("independent_check")), None)
    evidence["recorded_score"] = _hidden_score(folder, independent["id"]) if independent else None
    changed = folder / "deliverables" / "changed-files.json"
    try:
        changed_files = json.loads(changed.read_text(encoding="utf-8")) if changed.is_file() else None
    except json.JSONDecodeError:
        changed_files = None
    first, last = (events[0].get("utc"), events[-1].get("utc")) if timed else (None, None)
    return {
        "task": task["id"], "objective": task.get("objective"), "workflow": task.get("workflow"),
        "mode": task.get("mode"), "status": task.get("status"), "source": task.get("source"),
        "completed": task.get("status") == "done",
        "visible_acceptance_passed": visible_ok,
        "verified_completion": task.get("status") == "done" and visible_ok and evidence["evidence"] == "reverified",
        "independent_check": evidence,
        "time_seconds": {"timing": "available" if timed else UNAVAILABLE, "events": len(events),
                         "first_event": first, "last_event": last,
                         "task_wall": round(_seconds(first, last), 1) if timed else UNAVAILABLE,
                         "waiting_for_approval": round(waits, 1) if timed else UNAVAILABLE,
                         "model_steps": (round(sum(v for k, v in durations.items() if k in MODEL_KINDS), 1)
                                         if timed else UNAVAILABLE),
                         "by_kind": {k: round(v, 1) for k, v in sorted(durations.items())} if timed else UNAVAILABLE},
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
    }


def _operator_log(path):
    if not path:
        return []
    try:
        manual = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise PilotError(f"cannot read operator log: {e}") from None
    if not isinstance(manual, list) or not all(isinstance(m, dict) and m.get("kind") for m in manual):
        raise PilotError("operator log must be a JSON list of objects with a 'kind'")
    return manual


def _lineage(stage_a_folder, stage_a, stage_b_folder, stage_b, spec_folder):
    """Stage B must have started from Stage A's delivered documents: compare B's baseline with A's output."""
    problems = []
    if stage_a["task"] == stage_b["task"] or stage_a_folder.resolve() == stage_b_folder.resolve():
        problems.append("stage A and stage B are the same task")
    ta, tb = stage_a["time_seconds"], stage_b["time_seconds"]
    for label, times in (("A", ta), ("B", tb)):
        if times["timing"] != "available":
            problems.append(f"stage {label} has no valid start and end events")
    if not problems and _time(tb["first_event"]) < _time(ta["last_event"]):
        problems.append("stage B was created before stage A finished")
    changed = stage_a.get("changed_files")
    if not isinstance(changed, list) or not changed:
        return {"ok": False, "problems": problems + ["stage A delivered no changed-files.json"], "files": []}
    documents = [f for f in changed if isinstance(f, str) and f.startswith(spec_folder + "/")]
    for name in SPEC_DOCUMENTS:
        if f"{spec_folder}/{name}" not in documents:
            problems.append(f"stage A did not deliver {spec_folder}/{name}")
    for rel in documents:
        if Path(rel).is_absolute() or ".." in Path(rel).parts:
            problems.append(f"unsafe path {rel!r} in stage A changed files")
            continue
        a, b = stage_a_folder / "workspace" / rel, stage_b_folder / "baseline" / rel
        if not a.is_file():
            problems.append(f"{rel}: missing from stage A workspace")
        elif not b.is_file():
            problems.append(f"{rel}: missing from stage B baseline")
        elif _sha256_file(a) != _sha256_file(b):
            problems.append(f"{rel}: stage B started from different content")
    return {"ok": not problems, "problems": problems, "files": documents}


def _safe_spec_folder(spec_folder):
    text = str(spec_folder or "").replace("\\", "/").strip()
    rooted = text.startswith("/") or ":" in text
    text = text.rstrip("/")
    parts = text.split("/") if text else []
    if not parts or rooted or any(p in ("", ".", "..") for p in parts):
        raise PilotError(f"spec folder must be a nonempty relative path inside the project, got {spec_folder!r}")
    return "/".join(parts)


def combined(stage_a_folder, stage_b_folder, operator_log=None, verifier=None, spec_folder=DEFAULT_SPEC_FOLDER):
    """Score one pilot run: Stage A (specification) then Stage B (build from the Spec Kit draft).

    The run succeeds only when Stage A completed with its visible acceptance, Stage B is a reverified
    completion, and Stage B demonstrably started from Stage A's delivered documents.
    """
    if stage_b_folder is None:
        raise PilotError("stage B (the build task) is required")
    spec_folder = _safe_spec_folder(spec_folder)
    b = scorecard(stage_b_folder, verifier=verifier)
    a = scorecard(stage_a_folder) if stage_a_folder is not None else None
    manual = _operator_log(operator_log)
    reasons = []
    if a is None:
        reasons.append("stage A (specification) missing")
    elif not (a["completed"] and a["visible_acceptance_passed"]):
        reasons.append(f"stage A did not complete with visible acceptance (status {a['status']})")
    if not b["verified_completion"]:
        reasons.append(f"stage B is not a verified completion (status {b['status']}, "
                       f"evidence {b['independent_check']['evidence']})")
    lineage = (_lineage(Path(stage_a_folder), a, Path(stage_b_folder), b, spec_folder) if a is not None
               else {"ok": False, "problems": ["no stage A to trace"], "files": []})
    if not lineage["ok"]:
        reasons.append("source lineage from stage A to stage B not established")
    cards = [c for c in (a, b) if c is not None]
    timed = a is not None and all(c["time_seconds"]["timing"] == "available" for c in cards)

    def total(key):
        return round(sum(c["time_seconds"][key] for c in cards), 1) if timed else UNAVAILABLE

    if timed:
        end_to_end = round(_seconds(min((c["time_seconds"]["first_event"] for c in cards), key=_time),
                                    max((c["time_seconds"]["last_event"] for c in cards), key=_time)), 1)
        summed = total("task_wall")
        between = round(max(0.0, end_to_end - summed), 1)
    else:
        end_to_end = summed = between = UNAVAILABLE
    return {
        "pilot_success": not reasons, "reasons": reasons, "lineage": lineage,
        "totals": {
            "timing": "available" if timed else UNAVAILABLE,
            "end_to_end_wall_seconds": end_to_end,
            "summed_task_wall_seconds": summed,
            "between_tasks_seconds": between,
            "waiting_for_approval_seconds": total("waiting_for_approval"),
            "model_step_seconds": total("model_steps"),
            "approvals": sum(c["interventions"]["approvals"] for c in cards),
            "manual_interventions": len(manual),
            "interventions": sum(c["interventions"]["total"] for c in cards) + len(manual),
            "failed_attempts": sum(len(c["failures"]["failed_attempts"]) for c in cards),
            "corrections": sum(c["failures"]["corrections"] for c in cards),
            "escalations": sum(c["failures"]["escalations"] for c in cards),
            "interruptions": sum(c["failures"]["interruptions"] for c in cards),
            "independent_evidence": b["independent_check"]["evidence"],
            "recorded_hidden_score": b["independent_check"]["recorded_score"],
        },
        "manual_log": manual, "stage_a": a, "stage_b": b,
        "note": "recorded_hidden_score is the verifier log's own count; pilot_success needs reverified evidence, "
                "a completed stage A and verified lineage. Times come from event timestamps (1 s resolution); "
                "'unavailable' means a stage lacks valid start and end events, not zero time.",
    }
