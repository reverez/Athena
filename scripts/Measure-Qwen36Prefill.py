"""WP-04 prefill measurement for Qwen3.6-35B-A3B UD-Q4_K_XL on InferSSD at different host expert-cache budgets.

One direct request per prompt (no Hermes), a fixed ~5K-token prompt built from repository files, thinking off, 16
output tokens, cache_prompt false, a long client timeout. Per request: server timings (prompt_n, prompt_ms), wall
time and system-wide disk reads. Each budget is its own engine launch, under the inference lease and the resource
supervisor (same pattern as hermeslab/daemon.py).

Waits first (up to --wait-max-s) until no lease is held, no engine runs and available RAM >= --min-free-gib on
three checks 20 s apart. Arms run largest budget first. Receipt: experiments/qwen36-prefill-<stamp>/prefill.json.
"""
import argparse
import dataclasses
import importlib.util
import json
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psutil  # noqa: E402

from hermeslab import lease, ownership  # noqa: E402
from hermeslab.engine import engines_running  # noqa: E402
from hermeslab.paths import LEASE, stamp, utc  # noqa: E402
import resource_supervisor as rs  # noqa: E402

_spec = importlib.util.spec_from_file_location("qwen36_canary", ROOT / "scripts" / "Invoke-Qwen36Canary.py")
canary = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(canary)

RESERVE_GIB, OVERHEAD_GIB, MAX_BUDGET_MIB = 3.5, 3.0, 19 * 1024


def prompt_text(order):
    """~20K characters (~5K tokens) of fixed repository text; `order` reverses the file order for the second prompt."""
    files = sorted((ROOT / "benchmarks" / "multifile" / "parcel-ledger" / "fixture").rglob("*.*"))
    files += [ROOT / "docs" / "evaluation.md", ROOT / "docs" / "architecture.md", ROOT / "docs" / "safety-policy.md"]
    files = [f for f in files if f.suffix in (".md", ".py") and "__pycache__" not in f.parts]
    if order:
        files.reverse()
    body = "\n\n".join(f"=== {f.relative_to(ROOT).as_posix()} ===\n{f.read_text(encoding='utf-8')}" for f in files)
    return body[:20000] + "\n\nIn one short sentence, what is the main purpose of the material above?"


def avail_gib():
    return psutil.virtual_memory().available / 2**30


def wait_for_room(min_free, wait_max_s, log):
    t0, ok = time.monotonic(), 0
    while time.monotonic() - t0 < wait_max_s:
        free = avail_gib()
        if not LEASE.exists() and not engines_running() and free >= min_free:
            ok += 1
            if ok >= 3:
                return round(time.monotonic() - t0), free
        else:
            ok = 0
        log(f"waiting: lease={LEASE.exists()} engines={len(engines_running())} available={free:.2f} GiB")
        time.sleep(20)
    return None, avail_gib()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18082)
    ap.add_argument("--context", type=int, default=65536)
    ap.add_argument("--min-free-gib", type=float, default=15.0)
    ap.add_argument("--wait-max-s", type=int, default=4 * 3600)
    ap.add_argument("--request-timeout-s", type=int, default=2400)
    ap.add_argument("--small-budget-mib", type=int, default=1582)
    a = ap.parse_args()

    out = ROOT / "experiments" / f"qwen36-prefill-{stamp()}"
    out.mkdir(parents=True)
    rec = {"model": canary.MODEL, "engine": "inferssd", "context": a.context, "created": utc(), "arms": [],
           "method": {"output_tokens": 16, "thinking": False, "cache_prompt": False, "reserve_gib": RESERVE_GIB,
                      "overhead_gib": OVERHEAD_GIB}, "status": "waiting"}
    logf = (out / "run.log").open("a", encoding="utf-8")

    def log(msg):
        logf.write(f"{utc()} {msg}\n")
        logf.flush()

    def save():
        rs.write_atomic(out / "prefill.json", rec)

    save()
    waited, free = wait_for_room(a.min_free_gib, a.wait_max_s, log)
    if waited is None:
        rec.update(status=f"not started: no {a.min_free_gib} GiB free window within {a.wait_max_s} s",
                   available_gib_at_end=round(free, 2))
        save()
        print(rec["status"])
        return 3
    rec.update(waited_s=waited, available_gib_at_start=round(free, 2), started=utc())
    me = ownership.me()
    try:
        lease.acquire("bench:qwen36-prefill", owner=me)
    except lease.LeaseBusy as e:
        rec["status"] = f"not started: {e}"
        save()
        return 3

    policy = rs.Policy.load(None)
    policy.max_runtime_s = 3 * 3600
    sampler = rs.Sampler()
    first = sampler.sample()
    sup = rs.State(started=first["time"], disk_write_bytes0=first["disk_write_bytes"])
    tel = (out / "telemetry.jsonl").open("a", encoding="utf-8")
    summ = {"samples": 0, "warnings": [], "abort": None, "min_available_gib": first["available_gib"],
            "max_gpu_temp_c": first.get("gpu_temp_c"), "last": 0.0}
    engine = None

    def tick(stage):
        now = time.monotonic()
        if now - summ["last"] < 2.0:
            return
        summ["last"] = now
        s = sampler.sample()
        d = rs.evaluate(s, sup, policy)
        summ["samples"] += 1
        if s.get("available_gib") is not None:
            summ["min_available_gib"] = min(summ["min_available_gib"], s["available_gib"])
        if s.get("gpu_temp_c") is not None:
            summ["max_gpu_temp_c"] = max(summ["max_gpu_temp_c"] or 0, s["gpu_temp_c"])
        tel.write(json.dumps({**s, "stage": stage, "level": d.level, "reasons": d.reasons}) + "\n")
        tel.flush()
        if d.level == "warn":
            summ["warnings"] += [r for r in d.reasons if r not in summ["warnings"]]
        if d.level == "abort":
            summ["abort"] = d.reasons
            raise RuntimeError("supervisor abort: " + "; ".join(d.reasons))
        if engine is not None:
            engine._track()

    def supervised(stage, fn):
        box = {}

        def run():
            try:
                box["value"] = fn()
            except Exception as e:  # noqa: BLE001
                box["error"] = e
        th = threading.Thread(target=run, daemon=True)
        th.start()
        while th.is_alive():
            tick(stage)
            th.join(0.5)
        if "error" in box:
            raise box["error"]
        return box["value"]

    def reads():
        return sampler.sample()["disk_read_bytes"]

    rec["status"] = "running"
    save()
    try:
        large = min(MAX_BUDGET_MIB, int((avail_gib() - RESERVE_GIB - OVERHEAD_GIB) * 1024))
        budgets = [("large", large), ("small", a.small_budget_mib)]
        for label, budget in budgets:
            arm = {"label": label, "host_budget_mib": budget, "available_gib_before": round(avail_gib(), 2),
                   "requests": []}
            rec["arms"].append(arm)
            if budget < 1024:
                arm["status"] = "skipped: budget below 1 GiB"
                save()
                continue
            arm_dir = out / f"arm-{label}"
            arm_dir.mkdir()
            engine = canary.InferSSDEngine("qwen3.6-35b-a3b", {"engine": "inferssd", "path": canary.MODEL}, a.context,
                                           a.port, None, arm_dir, extra_sets=[f"host.budget_mib={budget}"])
            try:
                t0 = time.monotonic()
                model_id = engine.start(tick=tick, timeout=1200)
                arm["launch_s"] = round(time.monotonic() - t0, 1)
                for i, order in enumerate((False, True)):
                    body = {"model": model_id, "messages": [{"role": "user", "content": prompt_text(order)}],
                            "max_tokens": 16, "temperature": 0, "cache_prompt": False,
                            "chat_template_kwargs": {"enable_thinking": False}}
                    r0 = reads()
                    req = {"index": i, "prompt_chars": len(body["messages"][0]["content"])}
                    try:
                        data, sec = supervised(f"{label}:r{i}", lambda: canary.post(a.port, body, timeout=a.request_timeout_s))
                        tm = data.get("timings") or {}
                        req.update(wall_s=sec, prompt_n=tm.get("prompt_n"), prompt_ms=tm.get("prompt_ms"),
                                   prompt_tps=tm.get("prompt_per_second"), predicted_n=tm.get("predicted_n"),
                                   decode_tps=tm.get("predicted_per_second"), usage=data.get("usage"),
                                   reply=(data["choices"][0]["message"].get("content") or "")[:200])
                    except Exception as e:  # noqa: BLE001 - a timeout is a measurement
                        req.update(error=repr(e)[:300])
                    req["system_read_gib"] = round((reads() - r0) / 2**30, 2)
                    arm["requests"].append(req)
                    save()
                    log(f"{label} r{i}: {req}")
                    if "error" in req:
                        break
                arm["status"] = "done"
            finally:
                arm["stop"] = engine.stop()
                engine = None
                save()
        rec["status"] = "completed"
    except Exception as e:  # noqa: BLE001
        rec["status"] = "failed"
        rec["error"] = str(e)
        (out / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        if engine is not None:
            rec["stop_on_error"] = engine.stop()
        end = sampler.sample()
        tel.close()
        rec["supervisor"] = {"samples": summ["samples"], "warnings": summ["warnings"], "abort": summ["abort"],
                             "min_available_gib": summ["min_available_gib"], "max_gpu_temp_c": summ["max_gpu_temp_c"],
                             "system_write_gib": round((end["disk_write_bytes"] - first["disk_write_bytes"]) / 2**30, 3),
                             "system_read_gib": round((end["disk_read_bytes"] - first["disk_read_bytes"]) / 2**30, 3),
                             "policy": dataclasses.asdict(policy)}
        rec["ended"] = utc()
        save()
        lease.release(me)
        print(json.dumps({k: rec.get(k) for k in ("status", "arms", "supervisor", "error")}, indent=1, default=str)[:8000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
