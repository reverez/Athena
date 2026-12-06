"""WP-04 prefill measurement for Qwen3.6-35B-A3B UD-Q4_K_XL on InferSSD at different host expert-cache budgets.

Per request: one direct call (no Hermes) with a fixed ~5K-token prompt built from repository files, thinking off,
16 output tokens, cache_prompt false and a long client timeout. Recorded: server timings (prompt_n, prompt_ms),
wall time, system-wide disk reads and the prompt's sha256. Each arm is its own engine launch under the inference
lease and the resource supervisor.

Reproducibility (experimental-protocols.md, common rules):
- Arms run in a controlled order, by default A-B-A (A = large budget, B = small), to expose drift.
- The receipt records prompt hashes, the git commit and dirty state, sha256 of the runtime binaries and scripts, the
  arm order and every budget admission decision.

Safety (scripts/supervised_run.py, PR #1 review):
- Waits first (up to --wait-max-s) until no lease is held, no engine runs and available RAM >= --min-free-gib on
  three checks 20 s apart.
- Verifies model identity against the pinned record and receipt.
- Admission runs again after taking the lease and before every arm. An explicit --small-budget-mib must fit too.
- A supervisor abort or an operational failure stops the run; no further arm launches.
- Every launched engine's cleanup is proven (sr.stop_and_verify_engine): a stop() exception, a missing stop report,
  a surviving owned process or engine or a busy port fails the arm and stops the run. The lease is released only on
  a clean verdict; otherwise it is kept and the durable recovery barrier is written (see hermeslab.lease), which
  blocks every later lease.acquire() until scripts/Clear-InferenceRecovery.py clears it after inspection.

Status/exit: completed 0, refused 2, failed/partial 3, aborted 4.
Receipt: experiments/qwen36-prefill-<stamp>[-<n>]/prefill.json (-n only when the name is taken).
"""
import argparse
import dataclasses
import importlib.util
import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from hermeslab import lease, ownership  # noqa: E402
from hermeslab.engine import engines_running  # noqa: E402
from hermeslab.paths import stamp, utc  # noqa: E402
import resource_supervisor as rs  # noqa: E402
import supervised_run as sr  # noqa: E402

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


def request_body(model_id, order):
    return {"model": model_id, "messages": [{"role": "user", "content": prompt_text(order)}], "max_tokens": 16,
            "temperature": 0, "cache_prompt": False, "chat_template_kwargs": {"enable_thinking": False}}


def wait_for_room(min_free, wait_max_s, log, avail_fn=None, sleep=time.sleep):
    avail_fn = avail_fn or sr.available_gib  # resolved per call, so a patched sr.available_gib applies
    t0, ok = time.monotonic(), 0
    while time.monotonic() - t0 < wait_max_s:
        free = avail_fn()
        authority = lease.inspect()
        blocked = bool(authority["holder"] or authority["stale"] or authority["barrier"])
        engines = engines_running()
        if not blocked and not engines and free >= min_free:
            ok += 1
            if ok >= 3:
                return round(time.monotonic() - t0), free
        else:
            ok = 0
        log(f"waiting: inference authority blocked={blocked} engines={len(engines)} available={free:.2f} GiB")
        sleep(20)
    return None, avail_fn()


def plan_arms(order, large_mib, small_mib):
    """'ABA' -> [('A', 'large', large), ('B', 'small', small), ('A', 'large', large)]."""
    labels = {"A": ("large", large_mib), "B": ("small", small_mib)}
    if not order or any(c not in labels for c in order):
        raise ValueError(f"order must use only A and B, got {order!r}")
    return [(c, *labels[c]) for c in order]


def run_arms(arms, rec, sup, make_engine, request_fn, reads_fn, avail_fn, save=lambda: None, log=lambda m: None,
             cleanup_fn=None):
    """Run the arms in order. Stops at the first arm that is refused or fails; a SupervisorAbort propagates.
    Each arm gets status done (every request succeeded and its engine cleanup was proven), failed or refused.
    cleanup_fn(engine) -> {"ok": ...}; default sr.stop_and_verify_engine on the engine's port.
    Returns the arms' statuses."""
    cleanup_fn = cleanup_fn or (lambda e: sr.stop_and_verify_engine(e, getattr(e, "port", None)))
    for i, (code, label, budget) in enumerate(arms):
        sup.check()
        arm = {"index": i, "code": code, "label": label, "host_budget_mib": budget, "requests": []}
        rec["arms"].append(arm)
        adm = sr.admit_host_budget(avail_fn(), budget, RESERVE_GIB, OVERHEAD_GIB, MAX_BUDGET_MIB)
        arm["admission"] = adm
        if adm["selected_mib"] is None:
            arm["status"] = f"refused: {adm['reason']}"
            save()
            break
        engine = make_engine(arm, budget)
        try:
            t0 = time.monotonic()
            model_id = engine.start(tick=sup.tick, timeout=1200)
            arm["launch_s"] = round(time.monotonic() - t0, 1)
            failed = False
            for j, order in enumerate((False, True)):
                sup.check()
                body = request_body(model_id, order)
                req = {"index": j, "prompt_chars": len(body["messages"][0]["content"]),
                       "prompt_sha256": sr.body_hash(body)}
                r0 = reads_fn()
                try:
                    data, sec = sup.run(f"{code}{i}:r{j}", lambda cancel: request_fn(body))
                    tm = data.get("timings") or {}
                    req.update(wall_s=sec, prompt_n=tm.get("prompt_n"), prompt_ms=tm.get("prompt_ms"),
                               prompt_tps=tm.get("prompt_per_second"), predicted_n=tm.get("predicted_n"),
                               decode_tps=tm.get("predicted_per_second"), usage=data.get("usage"),
                               reply=(data["choices"][0]["message"].get("content") or "")[:200])
                except Exception as e:  # noqa: BLE001 - recorded; the arm fails and the run stops
                    req["error"] = repr(e)[:300]
                    failed = True
                req["system_read_gib"] = round((reads_fn() - r0) / 2**30, 2)
                arm["requests"].append(req)
                save()
                log(f"{code}{i} r{j}: {req}")
                if failed:
                    break
            arm["status"] = "failed" if failed else "done"
        except Exception as e:  # noqa: BLE001 - launch failure
            arm["status"] = "failed"
            arm["error"] = repr(e)[:300]
        finally:
            arm["engine_cleanup"] = cleanup_fn(engine)
            if not arm["engine_cleanup"].get("ok"):
                arm["status"] = "failed"
                arm.setdefault("error", "engine cleanup not proven: " + "; ".join(arm["engine_cleanup"]["problems"]))
            save()
        if arm["status"] != "done":
            break
    return [a.get("status") for a in rec["arms"]]


def arms_status(rec, planned, aborted=False, fatal=None):
    statuses = [a.get("status", "") for a in rec["arms"]]
    if aborted:
        return "aborted"
    done = sum(s == "done" for s in statuses)
    if fatal is not None or done < planned:
        return "partial" if done else "failed"
    return "completed"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18082)
    ap.add_argument("--context", type=int, default=65536)
    ap.add_argument("--min-free-gib", type=float, default=15.0)
    ap.add_argument("--wait-max-s", type=int, default=4 * 3600)
    ap.add_argument("--request-timeout-s", type=int, default=2400)
    ap.add_argument("--small-budget-mib", type=int, default=1582)
    ap.add_argument("--order", default="ABA", help="arm order over A=large, B=small (default ABA)")
    ap.add_argument("--full-hash", action="store_true")
    a = ap.parse_args(argv)

    try:  # unique per run, also for two runs in the same second; refuse cleanly before any lease or engine exists
        out = sr.new_run_dir(ROOT / "experiments", "qwen36-prefill", stamp)
    except sr.ReceiptDirError as e:
        print(f"refused: no receipt directory: {e}", file=sys.stderr)
        return sr.EXIT_REFUSED
    rec = {"model": canary.MODEL, "engine": "inferssd", "context": a.context, "created": utc(), "arms": [],
           "argv": sys.argv[1:] if argv is None else list(argv), "order": a.order,
           "method": {"output_tokens": 16, "thinking": False, "cache_prompt": False, "reserve_gib": RESERVE_GIB,
                      "overhead_gib": OVERHEAD_GIB, "prompts_sha256": [sr.body_hash(request_body("-", o))
                                                                          for o in (False, True)]},
           "runtime": sr.runtime_identity(canary.runtime_paths(), [Path(__file__), ROOT / "scripts" / "supervised_run.py",
                                                                   ROOT / "scripts" / "Invoke-Qwen36Canary.py"]),
           "status": "waiting"}
    logf = (out / "run.log").open("a", encoding="utf-8")

    def log(msg):
        logf.write(f"{utc()} {msg}\n")
        logf.flush()

    def save():
        rs.write_atomic(out / "prefill.json", rec)

    def refuse(reason):
        rec.update(status="refused", refusal=reason, exit_code=sr.EXIT_REFUSED, ended=utc())
        save()
        print(reason)
        return sr.EXIT_REFUSED

    save()
    try:
        plan_arms(a.order, 0, 0)
    except ValueError as e:
        return refuse(str(e))
    ident = sr.verify_model(ROOT / canary.MODEL, ROOT / canary.MODEL_META, full_hash=a.full_hash)
    rec["model_identity"] = ident
    if not ident["ok"]:
        return refuse(f"model identity: {ident['reason']}")
    waited, free = wait_for_room(a.min_free_gib, a.wait_max_s, log)
    if waited is None:
        rec["available_gib_at_end"] = round(free, 2)
        return refuse(f"no {a.min_free_gib} GiB free window within {a.wait_max_s} s")
    rec.update(waited_s=waited, available_gib_at_start=round(free, 2), started=utc())
    me = ownership.me()
    barrier = lease.recovery_required()
    if barrier is not None:
        return refuse(f"recovery required (previous cleanup not proven): {barrier.get('reason')}")
    try:
        lease.acquire("bench:qwen36-prefill", owner=me, port=a.port)
    except lease.LeaseBusy as e:
        return refuse(f"lease busy: {e}")

    policy = rs.Policy.load(None)
    policy.max_runtime_s = 3 * 3600
    holder = {"engine": None, "launched": []}
    sup = None
    fatal = None
    arms = []
    rec["status"] = "running"
    save()
    try:
        try:
            sup = sr.Supervision(policy, telemetry_path=out / "telemetry.jsonl",
                                 on_tick=lambda: holder["engine"]._track() if holder["engine"] is not None else None)
            # The large budget is decided once, after the lease, so every A arm uses the same value.
            large = sr.admit_host_budget(sr.available_gib(), None, RESERVE_GIB, OVERHEAD_GIB, MAX_BUDGET_MIB)
            rec["large_admission"] = large
            if large["selected_mib"] is None:
                raise RuntimeError(f"no admissible large budget: {large['reason']}")
            arms = plan_arms(a.order, large["selected_mib"], a.small_budget_mib)
            rec["plan"] = [{"code": c, "label": lb, "host_budget_mib": b} for c, lb, b in arms]

            def make_engine(arm, budget):
                arm_dir = out / f"arm-{arm['index']}-{arm['code']}-{arm['label']}"
                arm_dir.mkdir()
                holder["engine"] = canary.InferSSDEngine("qwen3.6-35b-a3b", {"engine": "inferssd", "path": canary.MODEL},
                                                         a.context, a.port, None, arm_dir,
                                                         extra_sets=[f"host.budget_mib={budget}"])
                holder["launched"].append((holder["engine"], arm))
                return holder["engine"]

            run_arms(arms, rec, sup, make_engine,
                     lambda body: canary.post(a.port, body, timeout=a.request_timeout_s),
                     lambda: sup.sampler.sample()["disk_read_bytes"], sr.available_gib, save, log)
        except sr.SupervisorAbort as e:
            rec["abort"] = str(e)
        except Exception as e:  # noqa: BLE001
            fatal = e
            rec["error"] = str(e)[:500]
            (out / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        finally:
            try:
                # Any launched engine without proven cleanup (stop raised past run_arms, or verification failed)
                # gets one more stop-and-verify; its evidence is recorded separately.
                for eng, arm in holder["launched"]:
                    if not (arm.get("engine_cleanup") or {}).get("ok"):
                        arm["engine_cleanup_retry"] = sr.stop_and_verify_engine(eng, a.port)
            finally:
                if sup is not None:
                    sup.close()
    finally:
        status = arms_status(rec, len(arms), aborted=bool(sup and sup.abort_reasons), fatal=fatal)
        cleanups = [arm.get("engine_cleanup_retry") or arm.get("engine_cleanup") for _, arm in holder["launched"]]
        verdict = sr.cleanup_verdict(sup, cleanups)
        rec.update(status=status, ended=utc())
        enrich = (lambda: rec.update(supervisor={**sup.summary(), "policy": dataclasses.asdict(policy)})) if sup else None
        try:
            sr.finish_run(verdict, me, rec, out, save, sup, [e for e, _ in holder["launched"]], enrich=enrich)
        finally:
            logf.close()
    print(json.dumps({k: rec.get(k) for k in ("status", "exit_code", "cleanup_ok", "cleanup", "arms", "error", "abort")}, indent=1,
                     default=str)[:8000])
    return rec["exit_code"]


if __name__ == "__main__":
    try:
        code = main()
    except BaseException:  # noqa: BLE001 - an escaped exception must never exit 1
        traceback.print_exc()
        code = sr.EXIT_FAILED
    sys.exit(code)
