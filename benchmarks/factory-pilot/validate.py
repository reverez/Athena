"""Validate a held-out factory pilot offline: the reference passes, every mutant fails a hidden check.

    python -B benchmarks/factory-pilot/validate.py stockroom [--runtime]

With --runtime the reference and one visible-test-passing mutant also go through the actual reviewed-verifier gate
(tasks.create(..., verifier_script=...) and runner.run with deterministic steps only, in temporary state).
No model, engine or network is used.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
SCORE = re.compile(r"^(\d+)/(\d+) checks passed\s*$", re.M)


def apply(root, mutant):
    path = root / mutant["file"]
    text = path.read_text(encoding="utf-8")
    if text.count(mutant["old"]) != 1:
        raise SystemExit(f"mutant {mutant['id']}: anchor not found exactly once in {mutant['file']}")
    path.write_text(text.replace(mutant["old"], mutant["new"]), encoding="utf-8")


def run_checker(checker, candidate):
    started = time.monotonic()
    r = subprocess.run([sys.executable, "-I", "-B", str(checker)], cwd=candidate, capture_output=True, text=True,
                       encoding="utf-8", timeout=600)
    found = SCORE.findall(r.stdout)
    fails = re.findall(r"^FAIL (\w+)", r.stdout, re.M)
    return {"returncode": r.returncode, "score": f"{found[-1][0]}/{found[-1][1]}" if found else None,
            "failed": fails, "seconds": round(time.monotonic() - started, 1)}


def runtime_gate(pilot, checker, mutant):
    """Reference and one mutant through tasks.create(verifier_script) + runner.run (deterministic steps)."""
    with tempfile.TemporaryDirectory() as temp:
        os.environ["HERMESLAB_STATE"] = str(Path(temp) / "state")
        sys.path.insert(0, str(PROJECT))
        from hermeslab import paths, runner, tasks, workflows

        if not (paths.TASKS.is_relative_to(Path(temp)) and paths.HELD_OUT.is_relative_to(Path(temp))):
            raise SystemExit("refusing: runtime state or held-out copies are not in the temporary folder")
        out = {}
        for label, m in (("reference", None), (mutant["id"], mutant)):
            project = Path(temp) / label
            shutil.copytree(pilot / "reference", project)
            if m:
                apply(project, m)
            steps = [workflows._s("verify", "Run visible acceptance", "verify"),
                     workflows._s("deliver", "Deliver patch", "deliver", ["verify"])]
            accept = [{"kind": "command", "command": c, "description": c}
                      for c in json.loads((pilot / "pilot.json").read_text(encoding="utf-8"))["visible_acceptance"]]
            task = tasks.create("stockroom pilot validation", "multi-file", steps, source=project,
                                acceptance=accept, verifier_script=checker)
            result = runner.run(task["id"], echo=lambda _m: None)
            log = paths.TASKS / task["id"] / "steps" / "independent-verify-1" / "independent.log"
            text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
            found = SCORE.findall(text)
            pinned = tasks.verifier_path(task["id"])
            task_tree = paths.TASKS / task["id"]
            held_out = (pinned.is_file() and not pinned.is_relative_to(task_tree)
                        and not any(f.is_file() and f.read_bytes() == pinned.read_bytes() for f in task_tree.rglob("*.py")))
            out[label] = {"status": result["status"], "steps": [s["status"] for s in result["steps"]],
                          "verifier_held_out_of_task_tree": held_out,
                          "hidden": f"{found[-1][0]}/{found[-1][1]}" if found else None,
                          "checker_in_criteria": str(checker) in runner.criteria_text(result),
                          "patch_delivered": (paths.TASKS / task["id"] / "deliverables" / "changes.patch").exists()}
        return out


def tree_digest(root):
    items = sorted((p.relative_to(root).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest())
                   for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    return hashlib.sha256(json.dumps(items).encode()).hexdigest()


def receipt_metadata(pilot, checker):
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=PROJECT, capture_output=True, text=True,
                              timeout=30).stdout.strip() or None
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", str(HERE)], cwd=PROJECT,
                                    capture_output=True, text=True, timeout=30).stdout.strip())
    except OSError:
        head, dirty = None, None
    return {"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "git_head": head, "pilot_files_modified": dirty, "python": sys.version.split()[0],
            "platform": sys.platform, "checker_sha256": hashlib.sha256(checker.read_bytes()).hexdigest(),
            "reference_tree_sha256": tree_digest(pilot / "reference"),
            "mutants_sha256": hashlib.sha256((pilot / "reference-mutants.json").read_bytes()).hexdigest(),
            "requirements_sha256": hashlib.sha256((pilot / "REQUIREMENTS.md").read_bytes()).hexdigest()}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("pilot")
    p.add_argument("--runtime", action="store_true", help="also exercise the runtime reviewed-verifier gate")
    p.add_argument("--out", help="also write the report as a JSON receipt (no local paths)")
    a = p.parse_args(argv)
    pilot = HERE / a.pilot
    meta = json.loads((pilot / "pilot.json").read_text(encoding="utf-8"))
    checker = pilot / meta["held_out"]["checker"]
    mutants = json.loads((pilot / meta["held_out"]["mutants"]).read_text(encoding="utf-8"))["mutants"]
    problems, report = [], {"pilot": a.pilot, "python": sys.version.split()[0]}
    with tempfile.TemporaryDirectory() as temp:
        ref = Path(temp) / "reference"
        shutil.copytree(pilot / "reference", ref)
        report["reference"] = run_checker(checker, ref)
        if report["reference"]["returncode"] != 0:
            problems.append(f"reference fails: {report['reference']['failed']}")
        report["mutants"] = {}
        for m in mutants:
            cand = Path(temp) / m["id"]
            shutil.copytree(pilot / "reference", cand)
            apply(cand, m)
            r = run_checker(checker, cand)
            report["mutants"][m["id"]] = r
            hidden_only = [f for f in r["failed"] if f != "project_tests_pass"]
            if r["returncode"] == 0 or not hidden_only:
                problems.append(f"mutant {m['id']} is not caught by a behavioural hidden check")
    if a.runtime:
        chosen = next(m for m in mutants if m["id"] == meta["held_out"]["runtime_mutant"])
        report["runtime"] = rt = runtime_gate(pilot, checker, chosen)
        if rt["reference"]["status"] != "done" or not rt["reference"]["patch_delivered"]:
            problems.append(f"reference did not pass the runtime gate: {rt['reference']}")
        bad = rt[chosen["id"]]
        # The chosen mutant passes the visible acceptance, so only the reviewed verifier can stop it.
        if bad["steps"] != ["done", "failed", "pending"] or bad["status"] != "needs-review" or bad["patch_delivered"]:
            problems.append(f"reviewed verifier did not stop the visible-passing mutant: {bad}")
        if any(v["checker_in_criteria"] for v in rt.values()):
            problems.append("checker path leaked into the agent-visible criteria")
        if not all(v["verifier_held_out_of_task_tree"] for v in rt.values()):
            problems.append("pinned verifier is inside, or copied into, the task tree")
    report["problems"] = problems
    report["valid"] = not problems
    report["receipt"] = receipt_metadata(pilot, checker)
    text = json.dumps(report, indent=2)
    print(text)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print("PILOT VALID" if not problems else "PILOT INVALID")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
