"""Run a bounded Gemma benchmark under the machine-wide inference lease."""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hermeslab import lease, ownership, registry  # noqa: E402
from hermeslab.engine import Engine  # noqa: E402
from hermeslab.paths import ROOT, stamp, utc, write_json  # noqa: E402

import resource_supervisor as rs  # noqa: E402
import supervised_run as sr  # noqa: E402


MODEL = "gemma-e4b"
START_TIMEOUT = 120
SUITE_TIMEOUT = 360
EXIT_CANCELLED = 130


def suite_command(args, out):
    flags = ["--port", str(args.port), "--output", str(out)]
    if args.suite == "verified":
        return [sys.executable, "-B", str(ROOT / "scripts" / "Test-RiefVerifiedProgram.py"), *flags,
                "--cases", str(args.verified_cases), "--language", args.language, "--seed", str(args.seed)]
    if args.feedback_run:
        flags += ["--feedback-run", args.feedback_run]
    return [sys.executable, "-B", str(ROOT / "scripts" / "Test-RiefRepairSuite.py"), *flags,
            "--tasks", *args.tasks, "--timeout", "90"]


def finish_run(args, out, rec, owner, engine, sup, code):
    problems = []
    if sup is not None:
        try:
            rec["workload_cleanup"] = sup.close()
        except (Exception, KeyboardInterrupt) as exc:
            problems.append(f"workload shutdown failed: {exc!r}")

    cleanups = []
    if engine is not None and engine.launcher is not None:
        try:
            rec["engine_cleanup"] = sr.stop_and_verify_engine(engine, args.port)
            cleanups.append(rec["engine_cleanup"])
        except (Exception, KeyboardInterrupt) as exc:
            problems.append(f"engine cleanup verification failed: {exc!r}")

    verdict = sr.cleanup_verdict(sup, cleanups)
    verdict["problems"].extend(problems)
    verdict["ok"] = not verdict["problems"]
    engines = [engine] if engine is not None else []
    receipt = out / "supervisor.json"
    rec.update(ended=utc(), cleanup=verdict, cleanup_ok=verdict["ok"], lease_released=None)
    if not verdict["ok"]:
        sr.settle_lease(verdict, owner, rec, out, sup, engines)
    else:
        try:
            write_json(receipt, rec)
        except (Exception, KeyboardInterrupt) as exc:
            rec["receipt_error"] = repr(exc)
            verdict = {"ok": False, "problems": [f"cleanup receipt not written: {exc!r}"]}
        sr.settle_lease(verdict, owner, rec, out, sup, engines)

    if not rec["cleanup_ok"]:
        print(f"Control suite cleanup failed: {rec['cleanup']['problems']}", file=sys.stderr, flush=True)
        if code not in (sr.EXIT_ABORTED, EXIT_CANCELLED):
            code = sr.EXIT_FAILED
        if rec["status"] == "completed":
            rec["status"] = "failed"
    rec["exit_code"] = code
    try:
        write_json(receipt, rec)
    except (Exception, KeyboardInterrupt) as exc:
        # A clean lease was released only if the cleanup proof was already on disk.
        print(f"Could not update {receipt}: {exc!r}", file=sys.stderr, flush=True)
    else:
        print(f"Control suite receipt: {receipt}", flush=True)
    return code


def run_suite(args, out):
    command = suite_command(args, out)
    rec = {"schema": 1, "model": MODEL, "context": args.context, "port": args.port, "suite": args.suite,
           "command": command, "started": utc(), "status": "failed"}
    owner = ownership.me()
    try:
        lease.acquire(f"bench:control:{out.name}", owner=owner, port=args.port)
    except lease.LeaseBusy as exc:
        rec.update(status="refused", error=str(exc), ended=utc(), exit_code=sr.EXIT_REFUSED)
        write_json(out / "supervisor.json", rec)
        print(f"Control suite refused: {exc}", file=sys.stderr, flush=True)
        return sr.EXIT_REFUSED

    engine = sup = None
    code = sr.EXIT_FAILED
    try:
        spec = registry.launchable(MODEL)
        # Keep the original immediate cutoff below 2 GiB and both stage deadlines.
        policy = rs.Policy(low_memory_grace_s=0, max_runtime_s=START_TIMEOUT + SUITE_TIMEOUT)
        sup = sr.Supervision(policy, telemetry_path=out / "telemetry.jsonl", interval_s=0.5,
                             on_tick=lambda: engine._track() if engine is not None else None)
        floor = max(8, spec["min_free_gib"])
        if sr.available_gib() < floor:
            rec["status"] = "refused"
            code = sr.EXIT_REFUSED
            raise RuntimeError(f"Require {floor:g} GiB available RAM before control launch")
        engine = Engine(MODEL, spec, args.context, args.port, log_dir=out)
        rec["model_id"] = engine.start(tick=sup.tick, timeout=START_TIMEOUT)
        print(f"Control ready: {out}", flush=True)
        with (out / "suite.log").open("w", encoding="utf-8") as log:
            outcome = sup.run("suite", lambda _cancel: sup.run_tree(command, log, SUITE_TIMEOUT, cwd=ROOT),
                              owns_processes=True)
        rec["workload"] = outcome
        if outcome["cancelled"]:
            raise KeyboardInterrupt
        if outcome["timed_out"]:
            raise TimeoutError("Control suite exceeded its time limit")
        if outcome["returncode"] != 0:
            raise RuntimeError(f"Control suite exited {outcome['returncode']}; see {out / 'suite.log'}")
        rec["status"] = "completed"
        code = sr.EXIT_OK
    except sr.SupervisorAbort as exc:
        rec.update(status="aborted", error=str(exc))
        code = sr.EXIT_ABORTED
        print(str(exc), file=sys.stderr, flush=True)
    except KeyboardInterrupt:
        rec.update(status="cancelled", error="cancelled (interrupted)")
        code = EXIT_CANCELLED
        print(rec["error"], file=sys.stderr, flush=True)
    except (Exception, SystemExit) as exc:
        rec["error"] = str(exc)
        print(f"Control suite {rec['status']}: {exc}", file=sys.stderr, flush=True)
    finally:
        code = finish_run(args, out, rec, owner, engine, sup, code)
    return code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--context", type=int, choices=(4096, 65536), default=4096)
    parser.add_argument("--tasks", nargs="+", choices=("interval", "topology", "rolling"),
                        default=["interval", "topology", "rolling"])
    parser.add_argument("--feedback-run")
    parser.add_argument("--suite", choices=("repair", "verified"), default="repair")
    parser.add_argument("--verified-cases", type=int, choices=range(1, 13), default=6)
    parser.add_argument("--language", choices=("expression", "statements"), default="expression")
    parser.add_argument("--seed", type=int, default=462811)
    parser.add_argument("--output-name")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("port must be in 1..65535")
    if args.output_name and not re.fullmatch(r"routed-[0-9]{8}-[0-9]{6}-specialist", args.output_name):
        parser.error("invalid routed output name")
    out = ROOT / "experiments" / (args.output_name or f"gemma-{args.suite}-suite-{stamp()}")
    out.mkdir(parents=True)  # Exclusive; historical or already-started runs must never be overwritten.
    return run_suite(args, out)


if __name__ == "__main__":
    sys.exit(main())
