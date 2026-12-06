"""Controlled resource/inference benchmark matrix (sequential, supervised, one variable per comparison).

Runs each arm of a JSON plan through Invoke-StrataThroughput.py (which takes the shared inference lease,
supervises RAM/commit/paging/GPU/writes, meters the engine process and cleans up by ownership record).
Before each arm it waits for the lease to be free and refuses arms whose RAM budget the admission policy
would not select at that moment (recorded as skipped, never forced). After each arm it extracts the
engine-log session row (scripts/Analyze-EngineLogs.py) and the arm's receipts into matrix.json.

    python -B scripts/Run-ResourceMatrix.py --plan benchmarks/resource-matrix/plan-20261205.json
"""
import argparse
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import resource_supervisor as rs  # noqa: E402
from hermeslab import lease  # noqa: E402
from hermeslab.engine import engines_running  # noqa: E402

spec = importlib.util.spec_from_file_location("ael", ROOT / "scripts" / "Analyze-EngineLogs.py")
ael = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ael)


def wait_lease(limit_s=5400):
    """Wait until no lease is held AND no engine runs (a dead lease holder can leave an orphaned engine
    that still holds the port and memory; 2026-12-05 B-ram1 failed on exactly that)."""
    t = time.monotonic()
    while True:
        info = lease.inspect()
        if info["barrier"] or info["stale"]:
            return False, "inference recovery required"
        if not info["holder"] and not engines_running():
            return True, None
        if time.monotonic() - t > limit_s:
            return False, "inference lease or engine still busy"
        time.sleep(15)


def arm_row(arm_dir):
    row = {}
    if arm_dir is None:
        return row
    log = arm_dir / "engine.log"
    if log.exists():
        sessions = [s for s in ael.parse(log) if s["requests"]]
        if sessions:
            row["engine"] = ael.summarise(sessions[-1])
    for name in ("supervisor.json", "repair-result.json", "result.json", "disk-stages.json"):
        p = arm_dir / name
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if name == "supervisor.json":
                row["supervisor"] = {k: data.get(k) for k in ("seconds", "abort", "warnings", "minimum_available_gib",
                                                               "system_read_gib", "system_write_gib", "max_gpu_temp_c",
                                                               "max_page_write_mib_s", "engine", "memory_accounting",
                                                               "cleanup_ok", "lease_released", "status", "exit_code")}
            elif name == "disk-stages.json":
                row["stages"] = data.get("stages")
            else:
                row[name.replace(".json", "")] = {k: data.get(k) for k in (
                    "passed", "request_seconds", "candidate_sha256", "hidden", "public_after", "hidden_after",
                    "hermes_exit", "agent_seconds", "tool_calls", "timings") if k in data}
    return row


def warning_stop(supervision):
    """The stop status for an arm's supervisor warnings, or None when the record proves there were none (#70).

    The performance protocol stops on any supervisor warning, not only on an abort. The supervisor records its
    reasons as a list of strings; a missing or malformed field cannot prove a clean arm, so it stops the matrix
    the same way a missing supervisor record does."""
    warnings = supervision.get("warnings")
    if not isinstance(warnings, list) or not all(isinstance(w, str) for w in warnings):
        return "stopped: supervisor warnings missing or malformed"
    if warnings:
        return "stopped: supervisor warning: " + "; ".join(warnings)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True, type=Path)
    ap.add_argument("--only", help="comma-separated arm ids")
    a = ap.parse_args(argv)
    plan = json.loads(a.plan.read_text(encoding="utf-8"))
    out_dir = ROOT / "experiments" / f"resource-matrix-{time.strftime('%Y%m%d-%H%M%S')}"
    out_dir.mkdir(parents=True)
    (out_dir / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    py = sys.executable
    results = []
    only = set(a.only.split(",")) if a.only else None
    exit_result = 0
    for index, arm in enumerate(plan["arms"], 1):
        if only and arm["id"] not in only:
            continue
        rec = {"id": arm["id"], "group": arm.get("group"), "arm": arm, "started": time.strftime("%Y-%m-%d %H:%M:%S")}
        ready, reason = wait_lease()
        if not ready:
            rec["status"] = f"refused: {reason}"
            results.append(rec)
            exit_result = 2
            break
        time.sleep(arm.get("settle_s", plan.get("settle_s", 45)))  # let the previous engine's memory return
        avail = psutil.virtual_memory().available / 2**30
        budget = arm.get("ram_budget_gib")
        adm = rs.admit_ram_budget(avail, arm["context"])
        rec["available_before_gib"] = round(avail, 2)
        rec["admission_now"] = adm
        if budget and (adm["selected_gib"] is None or adm["selected_gib"] < budget):
            rec["status"] = f"skipped: admission now selects {adm['selected_gib']} GiB < {budget} GiB"
            results.append(rec)
            (out_dir / "matrix.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
            print(f"[{arm['id']}] {rec['status']}", flush=True)
            continue
        output_name = f"strata-matrix-{out_dir.name.removeprefix('resource-matrix-')}-arm-{index}"
        arm_dir = ROOT / "experiments" / output_name
        cmd = [py, "-B", str(ROOT / "scripts" / "Invoke-StrataThroughput.py"), arm.get("mode", "dflash2"),
               "--context", str(arm["context"]), "--suite", arm["suite"],
               "--max-runtime-s", str(arm.get("max_runtime_s", 1800)), "--output-name", output_name]
        if arm["context"] > 4096:
            cmd += ["--kv", arm.get("kv", "q4_0")]
        if budget:
            cmd += ["--ram-budget-gib", str(budget), "--working-set-gib", str(budget + 8)]
        if arm.get("task"):
            cmd += ["--task", arm["task"]]
        if arm.get("hermes_variant"):
            cmd += ["--hermes-variant", arm["hermes_variant"]]
        for es in arm.get("engine_set", []):
            cmd += ["--engine-set", es]
        if arm.get("tag"):
            cmd += ["--tag", arm["tag"]]
        t = time.monotonic()
        print(f"[{arm['id']}] {' '.join(cmd[2:])}", flush=True)
        try:
            with (out_dir / f"{arm['id']}.log").open("w", encoding="utf-8") as log:
                rc = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode
        except (KeyboardInterrupt, OSError) as e:
            rc = 4 if isinstance(e, KeyboardInterrupt) else 3
            rec["error"] = repr(e)
        rec["returncode"] = rc
        rec["wall_s"] = round(time.monotonic() - t, 1)
        rec["arm_dir"] = str(arm_dir.relative_to(ROOT)) if arm_dir.is_dir() else None
        rec.update(arm_row(arm_dir))
        supervision = rec.get("supervisor", {})
        if rc:
            rec["status"] = f"exit {rc}"
            exit_result = rc
        elif (supervision.get("abort") or supervision.get("cleanup_ok") is not True
              or supervision.get("lease_released") is not True):
            rec["status"] = "stopped: cleanup or lease settlement unverified"
            exit_result = 3
        elif (warning := warning_stop(supervision)) is not None:
            rec["status"] = warning
            exit_result = 3
        else:
            rec["status"] = "ok"
        results.append(rec)
        (out_dir / "matrix.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        e = rec.get("engine", {})
        print(f"[{arm['id']}] {rec['status']} {rec['wall_s']} s decode {e.get('decode_tps')} t/s, prefill "
              f"{e.get('prefill_tps_long')}, turn {e.get('turn_overhead_s')} s, hit {e.get('decode_hit_pct')}%, "
              f"slots {e.get('gpu_cache_slots')}", flush=True)
        if exit_result:
            break
    (out_dir / "matrix.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"matrix: {out_dir / 'matrix.json'}")
    return exit_result


if __name__ == "__main__":
    raise SystemExit(main())
