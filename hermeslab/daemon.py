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
from .paths import (SESSION, SESSION_ACTIVITY, SESSION_STOP, SESSIONS, ensure_state, read_json, stamp, utc,
                    write_json)

import resource_supervisor as rs  # noqa: E402  (scripts/ is on sys.path via paths)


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
        if SESSION_STOP.exists():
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
            publish(activity={**{k: d[k] for k in ("idle_s", "source", "holds", "clients", "reason")},
                              "engine_read_mib_s": engine_activity.rate_mib_s, "checked": utc()})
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
    receipt_dir = SESSIONS / f"{stamp()}-{a.model}"
    receipt_dir.mkdir(parents=True)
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
        lease.acquire(f"session:{a.model}")
    except lease.LeaseBusy as e:
        publish(status="failed", reason=str(e))
        return 2
    SESSION_STOP.unlink(missing_ok=True)
    engine = None
    policy = rs.Policy.load(None if not a.policy else __import__("pathlib").Path(a.policy))
    policy.max_runtime_s = a.max_hours * 3600 + 600
    sampler = rs.Sampler()
    first = sampler.sample()
    sup_state = rs.State(started=first["time"], disk_write_bytes0=first["disk_write_bytes"])
    telemetry = (receipt_dir / "telemetry.jsonl").open("a", encoding="utf-8")
    summary = {"samples": 0, "warnings": [], "abort": None, "min_available_gib": first["available_gib"],
               "max_gpu_temp_c": first.get("gpu_temp_c"), "last": 0.0, "engine": {}}
    writers0 = rs.top_writers()
    meter = rs.EngineMeter()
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

    exit_code = 0
    budget = None
    try:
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
        engine = Engine(a.model, spec, context, a.port, budget, receipt_dir)
        model_id = engine.start(tick=tick)
        SESSION_ACTIVITY.touch()
        publish(status="ready", ready_at=utc(), model_id=model_id, engine_processes=list(engine.owned.values()))
        state["reason"] = serve(engine, tick, state, publish, idle_timeout_s=a.idle_minutes * 60,
                                max_lifetime_s=a.max_hours * 3600, engine_activity=engine_activity)
    except Exception as e:  # noqa: BLE001 - every failure path still stops the engine
        exit_code = 1
        state["reason"] = str(e)
        (receipt_dir / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        publish(status="failed" if state["status"] != "ready" else "stopping")
    finally:
        if state["status"] not in ("failed",):
            publish(status="stopping")
        stop_report = engine.stop() if engine is not None else None
        end = sampler.sample()
        telemetry.close()
        rs.write_atomic(receipt_dir / "receipt.json", {
            "model": a.model, "model_id": state.get("model_id"), "context": context, "admission": state.get("admission"),
            "policy": dataclasses.asdict(policy), "started": state["started"], "ready_at": state["ready_at"],
            "ended": utc(), "reason": state["reason"], "last_activity_check": state.get("activity"), "samples": summary["samples"], "warnings": summary["warnings"],
            "abort": summary["abort"], "min_available_gib": summary["min_available_gib"],
            "max_gpu_temp_c": summary["max_gpu_temp_c"],
            "system_write_gib": round((end["disk_write_bytes"] - first["disk_write_bytes"]) / 2**30, 3),
            "system_read_gib": round((end["disk_read_bytes"] - first["disk_read_bytes"]) / 2**30, 3),
            "engine": summary["engine"], "memory_accounting": rs.memory_accounting(state.get("admission"), budget,
                                                                                    summary),
            "stop": stop_report, "top_logical_writers": rs.writer_deltas(writers0, rs.top_writers(), 10),
            "unavailable_sensors": rs.Sampler.UNAVAILABLE})
        final = "failed" if exit_code and state["status"] in ("starting", "failed") else "stopped"
        publish(status=final, engine_processes=[], stopped_at=utc())
        SESSION_STOP.unlink(missing_ok=True)
        lease.release(me)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
