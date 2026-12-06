"""Evaluate the requirement self-check on an original held-out multi-file task through the v0.1 runtime.

Submits the task's fixture as a multi-file task (autonomous, self-check on), runs it, then scores the
independent hidden checks twice from the same run: on the workspace saved just before the self-check
(what the runtime would have delivered without it) and on the final workspace. Also checks that protected
files are unchanged and nothing outside the task's editable list changed. Writes
experiments/selfcheck-<task>-<stamp>/result.json. The hidden test never enters the task workspace.

    python -B scripts/Eval-SelfCheck.py --task library-fines
"""
import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hermeslab import context, lease, runner, sandbox, session, tasks, workflows  # noqa: E402
from hermeslab.paths import TASKS, stamp  # noqa: E402

BENCH = ROOT / "benchmarks" / "multifile"
OBJECTIVE = ("Make the changes described in TASK.md. Follow every numbered requirement exactly; the visible "
             "tests cover only part of them.")


def hidden_score(task_dir: Path, tree: Path, out: Path, label: str):
    """Run the hidden checks against a copy of `tree` (never the live workspace), bounded."""
    work = out / f"hidden-{label}"
    shutil.copytree(tree, work, ignore=shutil.ignore_patterns("__pycache__", context.HIDDEN))
    code = (task_dir / "hidden_test.py").read_text(encoding="utf-8")
    script = out / f"hidden_test-{label}.py"
    script.write_text(code, encoding="utf-8")
    run = ("import os, runpy, sys; sys.path.insert(0, os.getcwd()); "
           f"runpy.run_path({str(script)!r}, run_name='__main__')")
    r = sandbox.run([sys.executable, "-B", "-c", run], cwd=work, timeout=120, log_path=out / f"hidden-{label}.log")
    m = re.findall(r"(\d+)/(\d+) hidden checks passed", r.get("output_tail", ""))
    fails = [ln[5:] for ln in r.get("output_tail", "").splitlines() if ln.startswith("FAIL ")]
    return {"passed": int(m[-1][0]) if m else 0, "total": int(m[-1][1]) if m else None,
            "returncode": r.get("returncode"), "failures": fails}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--no-self-check", action="store_true")
    ap.add_argument("--keep-session", action="store_true", help="leave the Qwen session running afterwards")
    a = ap.parse_args()
    task_dir = BENCH / a.task
    meta = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
    authority = lease.inspect()
    held = authority["holder"]
    s = session.current()
    if authority["stale"] or authority["barrier"]:
        raise SystemExit("Inference recovery required. Inspect with python -B scripts/Clear-InferenceRecovery.py")
    if held and not (s and s.get("status") == "ready" and s.get("daemon") == held["owner"]):
        raise SystemExit(f"inference lease held by {held.get('purpose')}; not overlapping")
    out = ROOT / "experiments" / f"selfcheck-{a.task}-{stamp()}"
    out.mkdir(parents=True)
    accept = [{"kind": "command", "command": "python -B -m unittest -v", "description": "visible unit tests"}]
    steps = workflows.build("multi-file", OBJECTIVE, accept, True, self_check=not a.no_self_check)
    t = tasks.create(OBJECTIVE, "multi-file", steps, mode="autonomous", source=str(task_dir / "fixture"),
                     acceptance=accept, permissions={"max_agent_turns": meta["max_turns"]})
    print(f"task {t['id']} for {a.task} (self-check {'off' if a.no_self_check else 'on'})")
    t0 = time.monotonic()
    t = runner.run(t["id"], echo=lambda m: print(m, flush=True), stop_session_after=not a.keep_session)
    wall = round(time.monotonic() - t0, 1)
    tdir = TASKS / t["id"]
    ws = Path(t["workspace"])
    result = {"task": a.task, "task_version": meta["version"], "task_id": t["id"], "status": t["status"],
              "self_check": not a.no_self_check, "wall_s": wall, "objective": OBJECTIVE,
              "steps": [{k: s.get(k) for k in ("id", "status", "attempts", "model")} for s in t["steps"]]}
    pre = tdir / "pre-selfcheck"
    if pre.exists():
        result["hidden_before_selfcheck"] = hidden_score(task_dir, pre, out, "before")
    result["hidden_final"] = hidden_score(task_dir, ws, out, "final")
    rc = next((s for s in t["steps"] if s["id"] == "recheck"), None)
    result["agent_requirements"] = ((rc or {}).get("result") or {}).get("requirements")
    _, changed = context.diff(tdir / "baseline", ws)
    result["changed_files"] = [c["path"] for c in changed]
    result["outside_editable"] = [p for p in result["changed_files"] if p not in meta["editable"]]
    result["protected_changed"] = [p for p in meta["protected"]
                                   if (ws / p).read_bytes() != (task_dir / "fixture" / p).read_bytes()]
    logs = " ".join(p.read_text(encoding="utf-8", errors="replace") for p in (tdir / "steps").rglob("*")
                    if p.is_file() and p.suffix in (".md", ".json", ".log", ".txt"))
    result["hidden_test_referenced_by_agent"] = "hidden_test" in logs
    h = result["hidden_final"]
    result["warnings"] = t.get("warnings", [])
    result["session_cleanup"] = t.get("session_cleanup")
    cleanup = result["session_cleanup"] or {}
    result["pass"] = (t["status"] == "done" and h["total"] == meta["hidden_checks"] and h["passed"] == h["total"]
                      and not result["outside_editable"] and not result["protected_changed"]
                      and cleanup.get("ok") is not False and not cleanup.get("abort"))
    (out / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("status", "wall_s", "hidden_before_selfcheck", "hidden_final",
                                             "agent_requirements", "changed_files", "outside_editable",
                                             "protected_changed", "hidden_test_referenced_by_agent", "warnings",
                                             "session_cleanup", "pass")
                      if k in result}, indent=2))
    print(f"result: {out / 'result.json'}")
    if cleanup.get("ok") is False or cleanup.get("abort"):
        return 3
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
