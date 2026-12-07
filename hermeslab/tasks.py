"""Durable task store: one directory per task, task.json replaced atomically, events appended."""
import hashlib
import json
import os
import re
import secrets
import shutil
from pathlib import Path

from . import context, ownership, verification, workflows
from .paths import HELD_OUT, TASKS, ensure_state, read_json, stamp, utc, write_json

TERMINAL = ("done", "failed", "cancelled")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", "dist",
             "build", ".tox", ".idea", ".vs"}
MAX_COPY_BYTES = 200 * 2**20
MAX_FILE_BYTES = 5 * 2**20


def task_dir(task_id):
    if not re.fullmatch(r"t-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", task_id):
        raise SystemExit(f"invalid task id {task_id!r}")
    d = TASKS / task_id
    if not d.is_dir():
        raise SystemExit(f"no such task {task_id}")
    return d


def load(task_id):
    t = read_json(task_dir(task_id) / "task.json")
    if t is None:
        raise SystemExit(f"task {task_id} has no readable task.json")
    return t


def save(task):
    task["updated"] = utc()
    write_json(TASKS / task["id"] / "task.json", task)


def event(task, step, name, detail=None):
    line = {"utc": utc(), "task": task["id"], "step": step, "event": name, "detail": detail}
    with (TASKS / task["id"] / "events.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def events(task_id, tail=None):
    path = task_dir(task_id) / "events.jsonl"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(x) for x in (lines[-tail:] if tail else lines)]


def all_tasks():
    ensure_state()
    out = []
    for d in sorted(TASKS.iterdir()):
        t = read_json(d / "task.json")
        if t:
            out.append(t)
    return out


def cancel_requested(task_id):
    return (TASKS / task_id / "cancel").exists()


def request_cancel(task_id):
    (task_dir(task_id) / "cancel").write_text(utc(), encoding="utf-8")


def copy_source(source: Path, dest: Path):
    """Copy a source tree into the task workspace, skipping VCS/dependency dirs and large files."""
    total, skipped = 0, []
    for root, dirs, files in os.walk(source):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".hermeslab"))
        rel = Path(root).relative_to(source)
        for name in sorted(files):
            src = Path(root) / name
            try:
                size = src.stat().st_size
            except OSError:
                continue
            if size > MAX_FILE_BYTES:
                skipped.append(str(rel / name))
                continue
            total += size
            if total > MAX_COPY_BYTES:
                raise RuntimeError(f"source larger than {MAX_COPY_BYTES // 2**20} MiB after filtering; "
                                   "point the task at a smaller folder")
            target = dest / rel / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
    dest.mkdir(parents=True, exist_ok=True)
    return {"bytes": total, "skipped_large": skipped}


def candidate_digest(root: Path):
    """Hash the delivered candidate file set (not workspace metadata or bytecode)."""
    manifest, total = [], 0
    for path in context.files(root):
        size = path.stat().st_size
        total += size
        if size > MAX_FILE_BYTES or total > MAX_COPY_BYTES:
            raise ValueError("candidate exceeds the verification copy limits")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        manifest.append((path.relative_to(root).as_posix(), digest))
    return hashlib.sha256(json.dumps(manifest, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


def reviewed_candidate_matches(task):
    """Detect drift between a reviewed verification result and the current candidate."""
    check = task.get("independent_check") or {}
    expected = check.get("sha256")
    checks = [s for s in task["steps"] if s.get("independent_check")]
    if not expected or len(checks) != 1 or checks[0]["status"] != "done":
        return False
    proof = checks[0].get("result") or {}
    if proof.get("all_passed") is not True or proof.get("sha256") != expected:
        return False
    if check.get("format") == verification.FORMAT:
        path = task_dir(task["id"]) / "steps" / f"{checks[0]['id']}-{checks[0]['attempts']}" / verification.RECEIPT
        binding = verification_binding(task, checks[0], proof.get("candidate_sha256"), proof.get("challenge"))
        record, digest = verification.read_receipt(path, binding)
        if (not proof.get("challenge") or digest != proof.get("receipt_sha256") or not verification.passed(record)
                or not verification.execution_passed(proof) or proof.get("format") != verification.FORMAT
                or proof.get("assertions") != verification.counts(record)):
            return False
    elif check.get("format") is not None:
        return False
    try:
        pinned = verifier_path(task["id"])
        return (hashlib.sha256(pinned.read_bytes()).hexdigest() == expected
                and candidate_digest(Path(task["workspace"])) == proof.get("candidate_sha256"))
    except (OSError, ValueError):
        return False


def verification_binding(task, step, candidate, challenge):
    return {"task": task["id"], "step": step["id"], "attempt": step["attempts"], "candidate_sha256": candidate,
            "verifier_sha256": task["independent_check"]["sha256"], "challenge": challenge}


def create(objective, workflow, steps, mode="supervised", source=None, acceptance=None, criteria=None,
           permissions=None, verifier_script=None, verifier_format=None):
    if verifier_format is not None and (verifier_format != verification.FORMAT or not verifier_script):
        raise RuntimeError("structured verification requires a reviewed verification script")
    verifier = None
    if verifier_script:
        if not source or workflow not in workflows.CODE_CHANGING:
            raise RuntimeError("reviewed verification needs a source project and a code-changing workflow")
        path = Path(verifier_script).resolve()
        if path.is_relative_to(Path(source).resolve()) or path.suffix.lower() != ".py":
            raise RuntimeError("provide a reviewed Python verifier outside the source project")
        try:
            with path.open("rb") as script:
                verifier = script.read(MAX_FILE_BYTES + 1)
            if not verifier or len(verifier) > MAX_FILE_BYTES:
                raise ValueError("the verifier must fit in one task file")
            compile(verifier, path.name, "exec")
        except (OSError, SyntaxError, ValueError) as e:
            raise RuntimeError(f"invalid verification script: {e}") from e
        steps = workflows.with_independent_check(steps)
    ensure_state()
    task_id = f"t-{stamp()}-{secrets.token_hex(2)}"
    d = TASKS / task_id
    d.mkdir(parents=True)
    (d / "deliverables").mkdir()
    workspace = d / "workspace"
    copy = None
    if source:
        src = Path(source).resolve()
        if not src.is_dir():
            raise SystemExit(f"source folder not found: {src}")
        if src == d or d in src.parents or src in d.parents:
            raise SystemExit("source folder overlaps the task state directory")
        copy = copy_source(src, workspace)
    else:
        workspace.mkdir()
    task = {"schema": 1, "id": task_id, "created": utc(), "updated": utc(), "objective": objective,
            "workflow": workflow, "mode": mode, "source": str(Path(source).resolve()) if source else None,
            "workspace": str(workspace), "source_copy": copy, "acceptance": acceptance or [],
            "criteria": criteria or [], "permissions": {"workspace_only": True, "apply_to_source": False,
                                                       "network": False, "max_agent_turns": 14, "max_attempts": 2,
                                                       **(permissions or {})},
            "status": "queued", "runner": None, "steps": steps, "result": None, "error": None}
    if verifier is not None:
        pinned = HELD_OUT / task["id"] / "checks.py"
        pinned.parent.mkdir(parents=True)
        pinned.write_bytes(verifier)
        task["independent_check"] = {"sha256": hashlib.sha256(verifier).hexdigest()}
        if verifier_format is not None:
            task["independent_check"]["format"] = verifier_format
    # task.json is the runnable publication marker: load/all_tasks cannot
    # see a queued task until its baseline and initial event are prepared.
    # Preserve incomplete directories on error for operator inspection.
    snapshot(task)
    event(task, None, "created", {"workflow": workflow, "mode": mode, "source": task["source"]})
    write_json(d / "task.json", task)
    return task


def verifier_path(task_id):
    """The pinned reviewed verifier: held out of the task tree (HELD_OUT). Tasks created before the move keep their
    legacy state/tasks/<id>/verifier/checks.py, read only when no held-out copy exists."""
    held = HELD_OUT / task_id / "checks.py"
    legacy = TASKS / task_id / "verifier" / "checks.py"
    return legacy if not held.exists() and legacy.exists() else held


def snapshot(task):
    """Record the starting workspace so deliver can produce an exact patch."""
    ws = Path(task["workspace"])
    base = TASKS / task["id"] / "baseline"
    if base.exists():
        return
    shutil.copytree(ws, base, ignore=shutil.ignore_patterns("__pycache__"))


def claim(task):
    """Mark this process as the task's runner; refuse if another live runner holds it."""
    if task.get("runner") and ownership.alive(task["runner"]) and task["runner"] != ownership.me():
        raise RuntimeError(f"task {task['id']} is already being run by pid {task['runner']['pid']}")
    task["runner"] = ownership.me()
    save(task)


def recover_all():
    """Mark tasks whose runner died as interrupted; running steps go back to pending (attempts kept)."""
    changed = []
    for t in all_tasks():
        if t["status"] == "running" and not ownership.alive(t.get("runner")):
            for s in t["steps"]:
                if s["status"] == "running":
                    s["status"] = "pending"
                    s.setdefault("notes", []).append(f"interrupted {utc()}")
            t["status"] = "interrupted"
            t["runner"] = None
            save(t)
            event(t, None, "interrupted", "runner process no longer alive; resumable")
            changed.append(t["id"])
    return changed
