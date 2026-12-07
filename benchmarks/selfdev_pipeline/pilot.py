"""Attended-pilot wiring: the Lead pipeline driven against the native task store.

pipeline.py reviews byte maps supplied by a trusted caller. This module is that caller for one attended
task. Whatever the pipeline reviews is observed here from disk rather than supplied:

    start    reviewed pack, policy, registry and private reference -> pipeline.prepare; everything retained
    create   native tasks.create from the reviewed draft (the Lead, not the agent, creates the task), then
             freeze_task on the task.json bytes the runtime published
    gate     operator ran the task to the supervised decomposition gate: open_attempt on the published
             task, the bounded workspace capture, the retained context bytes
    review   task finished: close_attempt and review_history on the published final task.json bytes
    settle   the same retained receipt bytes, the native baseline, deliverables and candidate digest,
             two workspace captures around them: settle_projected

Observation is bounded and refuses links, reparse points, hard links and case aliases (factory.inventory
two-pass capture, then a byte read checked against it, then a third capture). Each value is retained in a
write-once custody directory, which must be disjoint from the task store, workspace and stage. Every step
reads its predecessors' pins from there and the pipeline re-checks every pin chain.

Not provided here: protection of the custody directory from other local writers (it is a plain directory;
ACL or isolation enforcement is separate work), process quiescence (the operator must not run the task
during a step), runner execution, gate approval, inference, cleanup, promotion. Every result keeps
authority false.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pipeline  # noqa: E402  (also puts the selfdev module directories on sys.path)
from pipeline import CONTEXT, PipelineError, pack_digest, require  # noqa: E402
from factory import inventory  # noqa: E402
from factory.scope_audit import ScopeError  # noqa: E402
from hermeslab import tasks  # noqa: E402

ENTRY_SCHEMA = "athena.selfdev-custody-entry.v1"
MAX_JSON_BYTES = 16 * 2**20
DELIVERABLES = ("changes.patch", "changed-files.json")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_plain(path, max_bytes=inventory.Limits().max_file_bytes):
    """Read one regular, unlinked file without following links; bounded."""
    path = Path(os.path.abspath(path))
    inventory.check_root(path.parent)
    st = path.lstat()
    require(inventory.plain(st) and stat.S_ISREG(st.st_mode) and st.st_nlink == 1,
            f"not a plain single-link file: {path.name}")
    require(st.st_size <= max_bytes, f"file exceeds the byte limit: {path.name}")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    try:
        require(inventory.same_file(st, os.fstat(fd)), f"file changed before reading: {path.name}")
        chunks, count = [], 0
        while True:
            block = os.read(fd, 1 << 20)
            if not block:
                break
            count += len(block)
            require(count <= max_bytes, f"file exceeds the byte limit: {path.name}")
            chunks.append(block)
    finally:
        os.close(fd)
    data = b"".join(chunks)
    after = path.lstat()
    require(inventory.identity(after) == inventory.identity(st) and len(data) == st.st_size,
            f"file changed while reading: {path.name}")
    return data


def observe(root, *, limits=inventory.Limits()):
    """Full workspace {path: bytes}: two-pass bounded inventory, byte reads checked against it, recapture."""
    root = Path(os.path.abspath(root))
    first = inventory.capture(root, limits=limits)
    files = {}
    for rel, digest in first["inventory"].items():
        data = read_plain(root.joinpath(*rel.split("/")), limits.max_file_bytes)
        require(sha(data) == digest, f"file changed between inventory and read: {rel}")
        files[rel] = data
    again = inventory.capture(root, limits=limits)
    require(again["inventory_sha256"] == first["inventory_sha256"], "workspace changed during observation")
    return files


def _disjoint(a, b):
    a, b = Path(a).resolve(), Path(b).resolve()
    return a != b and a not in b.parents and b not in a.parents


class Custody:
    """Write-once Lead retention: one JSON entry or byte file per name, never replaced."""

    def __init__(self, root):
        self.root = Path(os.path.abspath(root))
        self.root.mkdir(parents=True, exist_ok=True)
        inventory.check_root(self.root)
        for sub in ("transitions", "attempts"):
            (self.root / sub).mkdir(exist_ok=True)

    def require_disjoint(self, *others):
        for other in others:
            require(_disjoint(self.root, other), f"custody overlaps {other}")

    def _write(self, name, data):
        path = self.root / name
        try:
            with open(path, "xb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError:
            raise PipelineError(f"custody entry already retained: {name}") from None
        return sha(data)

    def put(self, name, value):
        entry = {"schema": ENTRY_SCHEMA, "name": name, "value": value, "value_sha256": pack_digest(value)}
        return self._write(name + ".json", json.dumps(entry, sort_keys=True, separators=(",", ":")).encode("utf-8"))

    def get(self, name):
        raw = read_plain(self.root / (name + ".json"), MAX_JSON_BYTES)
        entry = json.loads(raw.decode("utf-8"))
        require(isinstance(entry, dict) and entry.get("schema") == ENTRY_SCHEMA and entry.get("name") == name
                and pack_digest(entry.get("value")) == entry.get("value_sha256"),
                f"custody entry is inconsistent: {name}")
        return entry["value"]

    def put_bytes(self, name, data):
        return self._write(name + ".bin", data)

    def get_bytes(self, name, expected_sha256):
        data = read_plain(self.root / (name + ".bin"), MAX_JSON_BYTES)
        require(sha(data) == expected_sha256, f"retained bytes differ from their pin: {name}")
        return data


def _task_paths(task_id):
    require(isinstance(task_id, str) and pipeline.TASK_ID.fullmatch(task_id), "invalid task id")
    root = Path(tasks.TASKS) / task_id
    return root, root / "workspace", root / "baseline"


def _published(task_id):
    root, _, _ = _task_paths(task_id)
    raw = read_plain(root / "task.json", MAX_JSON_BYTES)
    task = json.loads(raw.decode("utf-8"))
    require(isinstance(task, dict) and task.get("id") == task_id, "published task belongs to another task")
    return raw, task


# --- steps -------------------------------------------------------------------------------------------

def start(custody, pack, *, expected_pack_sha256, policy, check_registry, expected_registry_sha256,
          private_reference, repo, git, scratch_parent):
    custody.require_disjoint(tasks.TASKS, repo, scratch_parent)
    prep = pipeline.prepare(pack, expected_pack_sha256=expected_pack_sha256, policy=policy,
                            check_registry=check_registry, expected_registry_sha256=expected_registry_sha256,
                            private_reference=private_reference, repo=repo, git=git, scratch_parent=scratch_parent)
    custody.put("start", {"pack": pack, "private_reference": private_reference, "record": prep["record"],
                          "record_sha256": prep["record_sha256"], "draft": prep["draft"], "staged": prep["staged"]})
    return {"status": prep["status"], "record_sha256": prep["record_sha256"], "submission_authorized": False}


def create(custody, *, verifier_path):
    s = custody.get("start")
    custody.require_disjoint(tasks.TASKS, s["record"]["stage_root"])
    d = copy.deepcopy(s["draft"])  # the runtime shares step objects with its caller
    created = tasks.create(d["objective"], d["workflow"], d["steps"], mode=d["mode"],
                           source=s["staged"]["source_root"], acceptance=d["acceptance"], criteria=d["criteria"],
                           permissions=d["permissions"], verifier_script=str(verifier_path))
    raw, task = _published(created["id"])
    frozen = pipeline.freeze_task(s["record"], s["record_sha256"], s["staged"], task, s["draft"],
                                  s["private_reference"], verifier_bytes=read_plain(verifier_path))
    custody.put("create", {"task_id": task["id"], "created_task_sha256": sha(raw), "prepared": frozen["prepared"],
                           "prepared_sha256": frozen["prepared_sha256"]})
    return {"status": frozen["status"], "task_id": task["id"], "prepared_sha256": frozen["prepared_sha256"],
            "execution_authorized": False,
            "next": f"run the task to the decomposition gate, then the gate step (task {task['id']})"}


def gate(custody, *, verifier_path):
    s, c = custody.get("start"), custody.get("create")
    raw, task = _published(c["task_id"])
    _, workspace, _ = _task_paths(c["task_id"])
    full = observe(workspace)
    require(CONTEXT in full, "the inspect context file is missing")
    opened = pipeline.open_attempt(s["record"], s["record_sha256"], c["prepared"], c["prepared_sha256"], task,
                                   verifier_bytes=read_plain(verifier_path),
                                   transition_dir=custody.root / "transitions",
                                   attempt_dir=custody.root / "attempts", after_inspect=full,
                                   context_bytes=full[CONTEXT])
    custody.put_bytes("context", full[CONTEXT])
    custody.put("gate", {"run": opened["run"], "run_sha256": opened["run_sha256"], "gate_task_sha256": sha(raw)})
    return {"status": opened["status"], "run_sha256": opened["run_sha256"], "approval_authorized": False,
            "next": f"approve the decomposition gate and run task {c['task_id']} to completion, then review"}


def review(custody, *, verifier_path):
    s, c, g = custody.get("start"), custody.get("create"), custody.get("gate")
    raw, _ = _published(c["task_id"])
    _, workspace, _ = _task_paths(c["task_id"])
    final = observe(workspace)
    context_bytes = custody.get_bytes("context", g["run"]["context_sha256"])
    finish = pipeline.close_attempt(s["record"], s["record_sha256"], g["run"], g["run_sha256"], task_raw=raw,
                                    task_pin=sha(raw), verifier_bytes=read_plain(verifier_path),
                                    attempt_dir=custody.root / "attempts", final=final)
    hist = pipeline.review_history(s["record"], s["record_sha256"], g["run"], g["run_sha256"], task_raw=raw,
                                   task_pin=sha(raw), verifier_bytes=read_plain(verifier_path),
                                   transition_dir=custody.root / "transitions",
                                   attempt_dir=custody.root / "attempts", finish_sha256=finish,
                                   context_bytes=context_bytes, final=final)
    custody.put_bytes("final-task", raw)
    custody.put("review", {"task_sha256": sha(raw), "finish_sha256": finish, "report": hist["report"],
                           "history_sha256": hist["history_sha256"]})
    return {"status": "history_reviewed", "history_sha256": hist["history_sha256"], "task_sha256": sha(raw)}


def settle(custody, *, verifier_path, python_executable, settlement=None):
    s, c, g, r = (custody.get(n) for n in ("start", "create", "gate", "review"))
    root, workspace, baseline = _task_paths(c["task_id"])
    raw = custody.get_bytes("final-task", r["task_sha256"])
    current, _ = _published(c["task_id"])
    require(current == raw, "the published task changed after the history review")
    before = observe(workspace)
    artifacts = {n: read_plain(root / "deliverables" / n) for n in DELIVERABLES}
    runtime_candidate = tasks.candidate_digest(workspace)
    base = observe(baseline)
    after = observe(workspace)
    report = pipeline.settle_projected(
        s["record"], s["record_sha256"], g["run"], g["run_sha256"], s["pack"], s["draft"], s["private_reference"],
        baseline=base, before_delivery=before, after_delivery=after, history_report=r["report"],
        history_sha256=r["history_sha256"], verifier_bytes=read_plain(verifier_path),
        context_bytes=custody.get_bytes("context", g["run"]["context_sha256"]),
        runtime_candidate_sha256=runtime_candidate, task_raw=raw, task_pin=r["task_sha256"], task_id=c["task_id"],
        python_executable=python_executable, delivery_artifacts=artifacts,
        delivery_pins={k: sha(v) for k, v in artifacts.items()}, settlement=settlement)
    custody.put("settle", report)
    return report


# --- command line ------------------------------------------------------------------------------------

def _json_file(path):
    return json.loads(read_plain(path, MAX_JSON_BYTES).decode("utf-8"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    for name in ("start", "create", "gate", "review", "settle"):
        p = sub.add_parser(name)
        p.add_argument("--custody", required=True, help="Lead custody directory, outside the task store")
        if name == "start":
            p.add_argument("--pack", required=True)
            p.add_argument("--pack-sha256", required=True, help="the reviewed pack pin, retained independently")
            p.add_argument("--policy", required=True)
            p.add_argument("--registry", required=True)
            p.add_argument("--registry-sha256", required=True)
            p.add_argument("--private-reference", required=True)
            p.add_argument("--repo", required=True)
            p.add_argument("--git", default="git")
            p.add_argument("--scratch", required=True)
        else:
            p.add_argument("--verifier", required=True, help="the reviewed independent verifier script")
        if name == "settle":
            p.add_argument("--python-executable", required=True, help="the interpreter the verify step used")
    a = ap.parse_args(argv)
    custody = Custody(a.custody)
    try:
        if a.step == "start":
            out = start(custody, _json_file(a.pack), expected_pack_sha256=a.pack_sha256, policy=_json_file(a.policy),
                        check_registry=_json_file(a.registry), expected_registry_sha256=a.registry_sha256,
                        private_reference=_json_file(a.private_reference), repo=Path(a.repo), git=a.git,
                        scratch_parent=Path(a.scratch))
        elif a.step == "settle":
            out = settle(custody, verifier_path=Path(a.verifier), python_executable=a.python_executable)
        else:
            out = globals()[a.step](custody, verifier_path=Path(a.verifier))
    except (PipelineError, ScopeError, ValueError, OSError) as exc:
        print(json.dumps({"status": "refused", "step": a.step, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(json.dumps(out, sort_keys=True, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
