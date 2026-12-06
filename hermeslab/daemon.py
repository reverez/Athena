"""Session daemon: the only owner of a live inference engine.

Takes the inference lease, admits a RAM budget, launches the engine, supervises it every ~2 s with the
resource supervisor (memory, commit, writes, paging, GPU temperature, free disk, telemetry gaps) and
stops it on an idle timeout, a maximum lifetime, a stop request, an engine failure or a supervisor abort.
Run with: python -B -m hermeslab.daemon --model qwen-flash-next
"""
import argparse
import dataclasses
import json
import sys
import time
import traceback

import psutil

from . import activity, lease, ownership, registry
from .engine import Engine
from .paths import SESSION, SESSION_ACTIVITY, SESSIONS, ensure_state, stamp, utc, write_json

import resource_supervisor as rs  # noqa: E402  (scripts/ is on sys.path via paths)
# The shared cleanup contract of the supervised experiment scripts (PR #1), reused as is, not reimplemented.
from supervised_run import cleanup_verdict, settle_lease, stop_and_verify_engine  # noqa: E402

EXIT_CLEANUP_NOT_PROVEN = 3  # same meaning as supervised_run.EXIT_FAILED: lease kept, recovery barrier written


class _StartupStopRequested(Exception):
    """An explicit clean stop before the session is ready."""


def shutdown(engine, port, owner, run_dir, write_receipt, cleanup_fn=None, path=None, finalize_state=None):
    """The only exit path of a daemon that holds the lease. Never raises for an ordinary exception.

    Fail-closed order:
    1. Stop and independently verify (stop_and_verify_engine): a stop exception, a missing stop report, a surviving
       owned process, any running inference engine or a busy port is a failure. An engine object whose launcher was
       never started launched nothing, so it is verified as "not launched".
    2. Cleanup not proven: keep the lease and write the durable recovery barrier now, before any receipt or
       telemetry work that could itself fail.
    3. Write the receipt (write_receipt(outcome)). A run without a receipt has no evidence of its cleanup, so a
       failed write also keeps the lease and writes the barrier.
    4. Finalize shared state before attempting to release the lease.
    Returns the outcome: cleanup, cleanup_ok, lease_released, recovery_required and any errors."""
    launched = engine is not None and getattr(engine, "launcher", None) is not None
    try:
        cleanup = (cleanup_fn or stop_and_verify_engine)(engine if launched else None, port)
    except Exception as e:  # noqa: BLE001 - a failed check is a failed cleanup, never a skipped one
        cleanup = {"ok": False, "launched": launched, "problems": [f"cleanup check raised {e!r}"[:300]]}
    verdict = cleanup_verdict(None, [cleanup])
    engines = [engine] if engine is not None else []
    out = {}
    if not verdict["ok"]:
        settle_lease(verdict, owner, out, run_dir, engines=engines, path=path)
    try:
        write_receipt({"cleanup": cleanup, "cleanup_ok": verdict["ok"], "cleanup_problems": verdict["problems"],
                       "lease_released": False if not verdict["ok"] else "after this receipt"})
        out["receipt_written"] = True
    except Exception as e:  # noqa: BLE001
        out["receipt_written"] = False
        out["receipt_error"] = repr(e)[:300]
    if verdict["ok"] and not out["receipt_written"]:
        verdict = {"ok": False, "problems": [f"receipt not written: {out['receipt_error']}"]}
        settle_lease(verdict, owner, out, run_dir, engines=engines, path=path)
    if finalize_state is not None:
        snapshot = {**out, "cleanup": verdict, "cleanup_ok": verdict["ok"],
                    "lease_released": None if verdict["ok"] else False, "recovery_required": not verdict["ok"]}
        try:
            finalize_state(snapshot)
        except OSError as e:
            out["session_state_error"] = repr(e)[:300]
            if verdict["ok"]:
                verdict = {"ok": False, "problems": [f"session state not finalized: {e!r}"[:300]]}
                settle_lease(verdict, owner, out, run_dir, engines=engines, path=path)
    if verdict["ok"]:
        settle_lease(verdict, owner, out, run_dir, engines=engines, path=path)
    out["cleanup_detail"] = cleanup
    out["recovery_required"] = not out["cleanup_ok"]
    return out


def serve(engine, tick, state, publish, idle_timeout_s, max_lifetime_s, engine_activity,
          poll_s=0.5, health_every_s=15, publish_every_s=30, stale_s=None, clients_folder=None, meter_grace_s=30):
    """Serve until a stop reason; returns it. Order: supervisor (tick raises on abort), explicit stop request,
    maximum lifetime, then idle. Idle uses every activity source (activity.idle_decision): it can never hold
    the session past a stop request, a supervisor abort or the maximum lifetime."""
    started = time.monotonic()
    last_health = last_publish = time.monotonic()
    pending = None  # wall time when the idle decision first said stop (cleared by any activity)
    while True:
        time.sleep(poll_s)
        engine._track()
        tick("serve")
        if activity.stop_requested(state):
            return "stop requested"
        if time.monotonic() - started > max_lifetime_s:
            return f"maximum lifetime {max_lifetime_s / 3600:g} h reached"
        try:
            mtime = SESSION_ACTIVITY.stat().st_mtime
        except OSError:
            mtime = None
        now = time.time()
        try:
            clients = activity.live_clients(state, now=now, stale_s=stale_s, folder=clients_folder)
            d = activity.idle_decision(now, idle_timeout_s, mtime, engine_activity.last_busy, clients)
        except (OSError, AttributeError, TypeError, ValueError):
            d = {"stop": False, "idle_s": None, "source": None, "holds": [], "clients": None,
                 "reason": "activity registry unavailable"}
        # Stop only once the engine meter has shown a quiet interval that ended after idle first said stop,
        # so a request that started in the last ~2 s (between meter samples) is never cut off. Bounded: a
        # meter that stops reporting cannot hold the session more than meter_grace_s past that point.
        if not d["stop"]:
            pending = None
        else:
            pending = pending or now
            quiet_seen = engine_activity.last_quiet is not None and engine_activity.last_quiet > pending
            if quiet_seen or now >= pending + meter_grace_s:
                return d["reason"]
        if time.monotonic() - last_publish >= publish_every_s:
            last_publish = time.monotonic()
            report = {**{k: d[k] for k in ("idle_s", "source", "holds", "clients", "reason")},
                      "engine_read_mib_s": engine_activity.rate_mib_s, "checked": utc()}
            try:
                publish(activity=report)
            except OSError as e:
                print(f"WARNING: could not publish session activity: {e!r}", file=sys.stderr)
        if time.monotonic() - last_health > health_every_s:
            last_health = time.monotonic()
            if not engine.engine_alive() or not engine.healthy():
                raise RuntimeError("engine stopped responding")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--context", type=int)
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--ram-budget-gib", default="auto")
    ap.add_argument("--idle-minutes", type=float, default=20)
    ap.add_argument("--max-hours", type=float, default=4)
    ap.add_argument("--policy")
    a = ap.parse_args(argv)
    ensure_state()
    spec = registry.launchable(a.model)
    context = a.context or spec["default_context"]
    if context not in spec["contexts"]:
        raise SystemExit(f"context {context} not verified for {a.model}: {spec['contexts']}")
    receipt_dir = unique_dir(SESSIONS, f"{stamp()}-{a.model}")
    me = ownership.me()
    state = {"schema": 1, "status": "starting", "model": a.model, "engine": spec["engine"], "port": a.port,
             "context": context, "daemon": me, "engine_processes": [], "started": utc(), "ready_at": None,
             "idle_timeout_s": a.idle_minutes * 60, "max_lifetime_s": a.max_hours * 3600, "reason": None,
             "receipt_dir": str(receipt_dir), "admission": None, "ram_budget_gib": None, "model_id": None,
             "policy": a.policy}

    def publish(**kw):
        state.update(kw)
        write_json(SESSION, state)

    try:
        lease.acquire(f"session:{a.model}", port=a.port)
    except lease.LeaseBusy as e:
        print(f"Session launch refused: {e}", file=sys.stderr)
        return 2
    engine = None
    policy = sampler = first = telemetry = None
    summary = {"samples": 0, "warnings": [], "abort": None, "min_available_gib": None,
               "max_gpu_temp_c": None, "last": 0.0, "engine": {}}
    writers0 = {}
    engine_activity = activity.EngineActivity()

    def engine_metrics():
        if engine is None:
            return {}
        pids = [r["pid"] for r in engine.owned.values()
                if r["name"].lower() in rs.EngineMeter.ENGINE_NAMES and ownership.still_ours(r) is not None]
        m = meter.read(pids)
        e = summary["engine"]
        for k, v in m.items():
            if k == "engine_read_gib" or k == "engine_write_gib":
                e[k] = v
            elif v is not None:
                e["max_" + k] = max(e.get("max_" + k, 0), v)
        return m

    def tick(stage):
        now = time.monotonic()
        if now - summary["last"] < 2.0:
            return
        summary["last"] = now
        try:
            sample = sampler.sample()
        except Exception as e:  # noqa: BLE001
            sample = {"time": now, "available_gib": psutil.virtual_memory().available / 2**30, "sampler_error": repr(e)}
        try:
            sample.update(engine_metrics())
            sample["engine_read_mib_s"] = engine_activity.observe(sample.get("engine_read_gib"), time.time())
        except Exception as e:  # noqa: BLE001 - accounting must never disable supervision
            sample["engine_meter_error"] = repr(e)
        decision = rs.evaluate(sample, sup_state, policy)
        summary["samples"] += 1
        if sample.get("available_gib") is not None:
            summary["min_available_gib"] = min(summary["min_available_gib"], sample["available_gib"])
        if sample.get("gpu_temp_c") is not None:
            summary["max_gpu_temp_c"] = max(summary["max_gpu_temp_c"] or 0, sample["gpu_temp_c"])
        telemetry.write(json.dumps({**sample, "stage": stage, "level": decision.level, "reasons": decision.reasons}) + "\n")
        telemetry.flush()
        if decision.level == "warn":
            for r in decision.reasons:
                if r not in summary["warnings"]:
                    summary["warnings"].append(r)
        if decision.level == "abort":
            summary["abort"] = decision.reasons
            raise RuntimeError("supervisor abort: " + "; ".join(decision.reasons))
        if engine is not None:
            state["engine_processes"] = list(engine.owned.values())

    def startup_tick(stage):
        tick(stage)
        if activity.stop_requested(state):
            raise _StartupStopRequested

    exit_code = 0
    budget = None
    try:
        publish(status="starting")
        policy = rs.Policy.load(None if not a.policy else __import__("pathlib").Path(a.policy))
        policy.max_runtime_s = a.max_hours * 3600 + 600
        sampler = rs.Sampler()
        first = sampler.sample()
        sup_state = rs.State(started=first["time"], disk_write_bytes0=first["disk_write_bytes"])
        summary.update(min_available_gib=first["available_gib"], max_gpu_temp_c=first.get("gpu_temp_c"))
        telemetry = (receipt_dir / "telemetry.jsonl").open("a", encoding="utf-8")
        writers0 = rs.top_writers()
        meter = rs.EngineMeter()
        if spec["engine"] == "strata":
            avail = psutil.virtual_memory().available / 2**30
            if avail < spec.get("min_free_gib", 12):
                raise RuntimeError(f"only {avail:.1f} GiB free; {a.model} needs {spec['min_free_gib']} GiB to start")
            adm = rs.admit_ram_budget(avail, context, a.ram_budget_gib if a.ram_budget_gib == "auto" else int(a.ram_budget_gib))
            if adm["selected_gib"] is None:
                raise RuntimeError("admission refused: " + adm["reason"])
            budget = adm["selected_gib"]
            publish(admission=adm, ram_budget_gib=budget)
        else:
            avail = psutil.virtual_memory().available / 2**30
            if avail < spec.get("min_free_gib", 8):
                raise RuntimeError(f"only {avail:.1f} GiB free; {a.model} needs {spec['min_free_gib']} GiB to start")
        startup_tick("launch")
        engine = Engine(a.model, spec, context, a.port, budget, receipt_dir)
        model_id = engine.start(tick=startup_tick)
        startup_tick("launch")
        SESSION_ACTIVITY.touch()
        publish(status="ready", ready_at=utc(), model_id=model_id, engine_processes=list(engine.owned.values()))
        state["reason"] = serve(engine, tick, state, publish, idle_timeout_s=a.idle_minutes * 60,
                                max_lifetime_s=a.max_hours * 3600, engine_activity=engine_activity)
    except _StartupStopRequested:
        state["reason"] = "stop requested"
    except (Exception, KeyboardInterrupt) as e:  # noqa: BLE001 - every failure path still stops the engine
        cancelled = isinstance(e, KeyboardInterrupt)
        exit_code = 130 if cancelled else 1
        state["reason"] = "cancelled (interrupted)" if cancelled else str(e)
        best_effort(lambda: (receipt_dir / "error.txt").write_text(traceback.format_exc(), encoding="utf-8"))
        best_effort(lambda: publish(status="failed" if state["status"] != "ready" else "stopping"))
    finally:
        if state["status"] not in ("failed",):
            best_effort(lambda: publish(status="stopping"))

        def receipt_base():
            # Telemetry and accounting are evidence, not gates: a failure here is recorded, never a reason to skip
            # cleanup verification or to release the lease without it.
            base = {"model": a.model, "model_id": state.get("model_id"), "context": context,
                    "admission": state.get("admission"), "policy": dataclasses.asdict(policy) if policy else None,
                    "started": state["started"], "ready_at": state["ready_at"], "ended": utc(),
                    "reason": state["reason"], "last_activity_check": state.get("activity"),
                    "samples": summary["samples"], "warnings": summary["warnings"], "abort": summary["abort"],
                    "min_available_gib": summary["min_available_gib"], "max_gpu_temp_c": summary["max_gpu_temp_c"],
                    "engine": summary["engine"], "unavailable_sensors": rs.Sampler.UNAVAILABLE, "telemetry_errors": []}
            for key, fn in (("telemetry_close", lambda: telemetry.close() if telemetry else None),
                            ("io", lambda: base.update(
                                system_write_gib=round((end()["disk_write_bytes"] - first["disk_write_bytes"]) / 2**30, 3),
                                system_read_gib=round((end()["disk_read_bytes"] - first["disk_read_bytes"]) / 2**30, 3))),
                            ("memory_accounting", lambda: base.update(
                                memory_accounting=rs.memory_accounting(state.get("admission"), budget, summary))),
                            ("top_logical_writers", lambda: base.update(
                                top_logical_writers=rs.writer_deltas(writers0, rs.top_writers(), 10)))):
                try:
                    fn()
                except Exception as e:  # noqa: BLE001
                    base["telemetry_errors"].append(f"{key}: {e!r}"[:300])
            return base

        end_sample = {}

        def end():
            if not end_sample:
                end_sample.update(sampler.sample())
            return end_sample

        receipt_data = {}

        def write_receipt(outcome):
            if not receipt_data:
                receipt_data.update(receipt_base(), stop=outcome.get("cleanup"))
            rs.write_atomic(receipt_dir / "receipt.json", {**receipt_data, **outcome})

        def finalize_state(outcome):
            final = "failed" if state["status"] == "failed" else "stopped"
            owned = (list(engine.owned.values()) if engine is not None else []) if not outcome["cleanup_ok"] else []
            activity.clear_stop(state)
            publish(status=final, engine_processes=owned, stopped_at=utc(), cleanup_ok=outcome["cleanup_ok"],
                    lease_released=outcome["lease_released"], recovery_required=outcome["recovery_required"],
                    cleanup_problems=outcome["cleanup"]["problems"],
                    recovery_barrier_error=outcome.get("recovery_barrier_error"),
                    receipt_error=outcome.get("receipt_error"))

        out = shutdown(engine, a.port, me, receipt_dir, write_receipt, finalize_state=finalize_state)
        if not out["cleanup_ok"]:
            exit_code = EXIT_CLEANUP_NOT_PROVEN
        # Only the per-run receipt may be updated after the lease handoff.
        if out["receipt_written"]:
            best_effort(lambda: write_receipt({**out, "cleanup": out["cleanup_detail"],
                                               "cleanup_problems": out["cleanup"]["problems"]}))
        for key in ("lease_release_error", "session_state_error"):
            if out.get(key):
                print(f"WARNING: {key}: {out[key]}", file=sys.stderr)
    return exit_code


def unique_dir(parent, name):
    """Create parent/name, or name-2, name-3, ... (stamps are per second; mkdir without exist_ok is atomic)."""
    parent.mkdir(parents=True, exist_ok=True)
    for i in range(1, 1000):
        d = parent / (name if i == 1 else f"{name}-{i}")
        try:
            d.mkdir()
            return d
        except FileExistsError:
            continue
    raise RuntimeError(f"no free receipt directory for {name}")


def best_effort(fn):
    """Run a state/evidence write that must never prevent cleanup or lease settlement."""
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        print(f"WARNING: {e!r}", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
