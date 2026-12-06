"""WP-04 load canary for Qwen3.6-35B-A3B UD-Q4_K_XL on InferSSD (candidate model, not in the verified registry).

Probes, each checked on its own:
  P1 /v1/models answers.
  P2 exact-answer chat.
  P3 OpenAI tool call with exact arguments, then a follow-up answer.
  P4 one Hermes one-shot that must use the terminal, verified from the file it writes.
Optionally adds tool-call variants and benchmarks/multifile tasks.

Safety (scripts/supervised_run.py, PR #1 review):
- Preflight (refused unless all pass): model identity against config/model-Qwen3.6-35B-A3B-GGUF.json and its
  verified download receipt; no lease; no engine running; port free; RAM admission.
- RAM admission is re-checked after taking the lease and immediately before the launch. An explicit
  --host-budget-mib must fit under the same cap.
- A supervisor abort is fatal: it cannot be caught by probe handlers, and no probe starts after it.
- Harness and Hermes process trees run in kill-on-close Job Objects. Their exit codes are judged together with
  their result files (sr.tree_outcome): a crashed harness is an error even when an output file exists.
- Cleanup is proven, not assumed (sr.stop_and_verify_engine, sr.cleanup_verdict): an exception from engine.stop(),
  a missing stop report, a surviving owned process or engine, a busy port or a live process-owning worker all make
  it unclean. Then the lease is kept AND the durable recovery barrier is written (state/recovery-required.json),
  which blocks every later lease.acquire() until scripts/Clear-InferenceRecovery.py clears it after inspection.

Status and exit code: completed 0, completed_model_negative 1, refused 2, failed/partial 3, aborted 4.
Receipt: experiments/qwen36-canary-<stamp>[-<n>]/canary.json (-n only when the name is taken) (+ telemetry.jsonl, launch.log, hermes step dirs).
Run: runtimes/strata-0.2.24/control/python/python.exe -B scripts/Invoke-Qwen36Canary.py [--host-budget-mib N]
"""
import argparse
import dataclasses
import json
import sys
import time
import traceback
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from hermeslab import hermes, lease, ownership  # noqa: E402
from hermeslab.engine import Engine, engines_running, port_free  # noqa: E402
from hermeslab.paths import stamp, utc  # noqa: E402
import resource_supervisor as rs  # noqa: E402
import supervised_run as sr  # noqa: E402

MODEL = "models/qwen36-35b-a3b/Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf"
MODEL_META = "config/model-Qwen3.6-35B-A3B-GGUF.json"
RESERVE_GIB, OVERHEAD_GIB, CAP_MIB = 3.5, 4.5, 8 * 1024


class InferSSDEngine(Engine):
    def __init__(self, *a, extra_sets=(), **kw):
        super().__init__(*a, **kw)
        self.extra_sets = list(extra_sets)

    def _gemma(self):  # the generic InferSSD launch, plus typed settings
        cmd, env, cwd, stop = super()._gemma()
        for s in self.extra_sets:
            cmd += ["--set", s]
        return cmd, env, cwd, stop


def post(port, body, timeout=900):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t = time.monotonic()
    with opener.open(req, timeout=timeout) as r:
        data = json.load(r)
    return data, round(time.monotonic() - t, 2)


def runtime_paths():
    return sorted((ROOT / "runtimes").rglob("inferssd.exe")) + sorted((ROOT / "runtimes").rglob("inferssd-server.exe"))


TOOLS = [{"type": "function", "function": {"name": "add", "description": "Add two integers.",
          "parameters": {"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                         "required": ["a", "b"]}}}]
TOOL_PROMPT = "Use the add tool to add 1234 and 5678, then tell me the result."


def tool_probe(sup, name, port, model_id, extra, post_fn=post):
    """One tool-call probe: exact call, then a follow-up answer from the tool result.
    Exceptions become outcome 'error'. SupervisorAbort (a BaseException) propagates."""
    msgs = [{"role": "user", "content": TOOL_PROMPT}]
    body = {"model": model_id, "messages": msgs, "tools": TOOLS, "temperature": 0, **extra}
    r = {"prompt_sha256": sr.body_hash(body), "request": dict(extra)}
    try:
        data, sec = sup.run(name, lambda cancel: post_fn(port, body))
        m = data["choices"][0]["message"]
        calls = m.get("tool_calls") or []
        r.update(seconds_call=sec, finish_reason=data["choices"][0].get("finish_reason"), raw_tool_calls=calls,
                 content=(m.get("content") or "")[:300], usage=data.get("usage"))
        ok = False
        if len(calls) == 1 and calls[0]["function"]["name"] == "add":
            try:
                args = json.loads(calls[0]["function"]["arguments"])
                ok = {int(args["a"]), int(args["b"])} == {1234, 5678}
            except (ValueError, KeyError, TypeError):
                pass
        r["call_ok"] = ok
        if ok:
            body2 = dict(body, messages=msgs + [{"role": "assistant", "content": m.get("content") or "", "tool_calls": calls},
                                                {"role": "tool", "tool_call_id": calls[0].get("id", "call_0"),
                                                 "content": "6912"}])
            body2.pop("tool_choice", None)
            data, sec2 = sup.run(name + "b", lambda cancel: post_fn(port, body2))
            final = data["choices"][0]["message"].get("content") or ""
            r.update(seconds_answer=sec2, answer=final[:300], answer_ok="6912" in final.replace(",", ""))
        r["pass"] = bool(ok and r.get("answer_ok"))
        r["outcome"] = sr.outcome(r["pass"])
    except Exception as e:  # noqa: BLE001 - an operational failure is recorded as 'error', never as a model result
        r.update({"error": repr(e)[:300], "outcome": "error", "pass": False})
    return r


TOOL_VARIANTS = {"P3_required_nothink": {"tool_choice": "required", "chat_template_kwargs": {"enable_thinking": False},
                                         "max_tokens": 512},
                 "P3_auto_think": {"tool_choice": "auto", "max_tokens": 3072}}


def run_tool_variants(sup, port, model_id, rec, save=lambda: None, post_fn=post):
    for name, extra in TOOL_VARIANTS.items():
        sup.check()  # no new variant after an abort
        rec["probes"][name] = tool_probe(sup, name, port, model_id, extra, post_fn)
        save()


def chat_probe(sup, port, model_id, post_fn=post):
    body = {"model": model_id, "messages": [{"role": "user", "content": "What is 17*23? Reply with only the number."}],
            "max_tokens": 64, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}}
    r = {"prompt_sha256": sr.body_hash(body)}
    try:
        data, sec = sup.run("P2", lambda cancel: post_fn(port, body))
        text = (data["choices"][0]["message"].get("content") or "").strip()
        r.update({"content": text[:200], "seconds": sec, "usage": data.get("usage"), "timings": data.get("timings"),
                  "pass": text.rstrip(".") == "391"})
        r["outcome"] = sr.outcome(r["pass"])
    except Exception as e:  # noqa: BLE001
        r.update({"error": repr(e)[:300], "outcome": "error", "pass": False})
    return r


def hermes_probe(sup, out, port, model_id, context, timeout_s=900):
    """P4: Hermes one-shot in a kill-on-close job; verified from the file it writes."""
    ws = out / "p4-workspace"
    ws.mkdir()
    nums = [17, 254, 3, 998, 41, 600, 72]
    (ws / "numbers.txt").write_text("\n".join(map(str, nums)) + "\n", encoding="utf-8")
    session = {"port": port, "model_id": model_id, "context": context}
    prompt = ("In the current directory there is numbers.txt with one integer per line. Using the terminal, "
              "compute their sum and write only that number to a new file result.txt. Then reply DONE.")
    step = out / "p4-hermes"
    step.mkdir()
    r = {"prompt_sha256": sr.body_hash({"messages": [{"role": "user", "content": prompt}]}), "expected": sum(nums)}
    try:
        base, env = hermes.profile_env(step / "hermes-home", session, ws, 6, ("terminal",))
        cmd = base[:4] + ["--oneshot", "-q", prompt] + base[4:]
        with (step / "agent-transcript.log").open("w", encoding="utf-8") as lg:
            run = sup.run("P4", lambda cancel: sup.run_tree(cmd, lg, timeout_s, cwd=ws, env=env),
                          owns_processes=True)
        state = hermes.read_state(step / "hermes-home")
        got = (ws / "result.txt").read_text(encoding="utf-8").strip() if (ws / "result.txt").exists() else None
        r.update(run=run, tool_call_count=len(state["tool_calls"]), tool_results=state["tool_results"],
                 final=(state["final"] or "")[:300], result_txt=got)
        r["pass"] = got == str(sum(nums)) and run.get("returncode") == 0
        # Hermes must exit 0: a wrong or missing result.txt after a clean exit is the model's failure; any other
        # exit code, a timeout or a cancellation is an operational error even if result.txt is correct.
        r["outcome"] = sr.tree_outcome(run, got == str(sum(nums)), model_negative_codes=(0,))
    except Exception as e:  # noqa: BLE001
        r.update({"error": repr(e)[:300], "outcome": "error", "pass": False})
    return r


def task_probe(sup, out, task, port, context, timeout_s):
    tdir = out / f"task-{task}"
    tdir.mkdir()
    cmd = [sys.executable, "-B", str(ROOT / "scripts" / "Test-HermesMultiFileTask.py"), "--port", str(port),
           "--context", str(context), "--output", str(tdir), "--task", task]
    t1 = time.monotonic()
    r = {}
    try:
        with (tdir / "harness.log").open("w", encoding="utf-8") as lg:
            run = sup.run(f"task:{task}", lambda cancel: sup.run_tree(cmd, lg, timeout_s), owns_processes=True)
        res = json.loads((tdir / "result.json").read_text(encoding="utf-8")) if (tdir / "result.json").exists() else None
        r = {"run": run, "wall_s": round(time.monotonic() - t1, 1)}
        if res is not None:
            r.update({k: res.get(k) for k in ("passed", "hidden_checks_passed", "hidden_checks_total", "agent_seconds",
                                               "hermes_exit", "public_after_exit", "changed_files", "prompt_version")})
        # Test-HermesMultiFileTask.py exits 0 when the task passed and 1 when it ran and failed; anything else, or
        # an exit code that contradicts result.json, is an operational error, not a quality result.
        r["outcome"] = sr.tree_outcome(run, None if res is None else bool(res.get("passed")), model_negative_codes=(1,))
    except Exception as e:  # noqa: BLE001
        r.update({"error": repr(e)[:300], "outcome": "error"})
    return r


def preflight(a, rec, avail_fn=None):
    """Returns None when everything passes, else the refusal reason."""
    ident = sr.verify_model(ROOT / MODEL, ROOT / MODEL_META, full_hash=a.full_hash)
    rec["model_identity"] = ident
    if not ident["ok"]:
        return f"model identity: {ident['reason']}"
    authority = lease.inspect()
    barrier = authority["barrier"]
    if barrier is not None:
        return f"recovery required (previous cleanup not proven): {barrier.get('reason')}"
    if authority["holder"] or authority["stale"]:
        return f"inference authority busy or requires inspection: {authority['path']}"
    if engines_running():
        return f"engine already running: {engines_running()}"
    if not port_free(a.port):
        return f"port {a.port} in use"
    adm = sr.admit_host_budget((avail_fn or sr.available_gib)(), a.host_budget_mib, RESERVE_GIB, OVERHEAD_GIB, CAP_MIB)
    rec["admission"] = [dict(adm, stage="preflight")]
    if adm["selected_mib"] is None:
        return f"RAM admission: {adm['reason']}"
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18082)
    ap.add_argument("--context", type=int, default=65536)
    ap.add_argument("--host-budget-mib", type=int)
    ap.add_argument("--full-hash", action="store_true", help="rehash the model file instead of trusting its receipt")
    ap.add_argument("--skip-hermes", action="store_true")
    ap.add_argument("--skip-basic", action="store_true", help="skip P2-P4 (keep P1)")
    ap.add_argument("--tool-variants", action="store_true", help="P3 with tool_choice=required, and with thinking on")
    ap.add_argument("--task-timeout-s", type=int, default=1500)
    ap.add_argument("--tasks", default="", help="comma-separated benchmarks/multifile tasks via Test-HermesMultiFileTask.py")
    a = ap.parse_args(argv)

    try:  # unique per run, also for two runs in the same second; refuse cleanly before any lease or engine exists
        out = sr.new_run_dir(ROOT / "experiments", f"qwen36-{'trial' if a.tasks else 'canary'}", stamp)
    except sr.ReceiptDirError as e:
        print(f"refused: no receipt directory: {e}", file=sys.stderr)
        return sr.EXIT_REFUSED
    rec = {"model": MODEL, "engine": "inferssd", "context": a.context, "port": a.port, "started": utc(), "probes": {},
           "argv": sys.argv[1:] if argv is None else list(argv), "status": "preflight",
           "runtime": sr.runtime_identity(runtime_paths(), [Path(__file__), ROOT / "scripts" / "supervised_run.py"])}

    def save():
        rs.write_atomic(out / "canary.json", rec)

    me = ownership.me()
    refusal = preflight(a, rec)
    if refusal is None:
        try:
            lease.acquire("canary:qwen3.6-35b-a3b", owner=me, port=a.port)
        except lease.LeaseBusy as e:
            refusal = f"lease busy: {e}"
    if refusal is not None:
        rec.update(status="refused", refusal=refusal, ended=utc(), exit_code=sr.EXIT_REFUSED)
        save()
        print(refusal)
        return sr.EXIT_REFUSED

    policy = rs.Policy.load(None)
    policy.max_runtime_s = 3600
    engine = None
    sup = None
    fatal = None
    try:
        try:
            sup = sr.Supervision(policy, telemetry_path=out / "telemetry.jsonl",
                                 on_tick=lambda: engine._track() if engine is not None else None)
            adm = sr.admit_host_budget(sr.available_gib(), a.host_budget_mib, RESERVE_GIB, OVERHEAD_GIB, CAP_MIB)
            rec["admission"].append(dict(adm, stage="before launch"))
            if adm["selected_mib"] is None:
                raise RuntimeError(f"RAM admission before launch: {adm['reason']}")
            sets = [f"host.budget_mib={adm['selected_mib']}"]
            rec["settings"] = sets
            sup.check()
            engine = InferSSDEngine("qwen3.6-35b-a3b", {"engine": "inferssd", "path": MODEL}, a.context, a.port,
                                    None, out, extra_sets=sets)
            t0 = time.monotonic()
            model_id = engine.start(tick=sup.tick, timeout=1200)
            rec.update(launch_s=round(time.monotonic() - t0, 1), model_id=model_id)
            rec["probes"]["P1_models"] = {"pass": bool(model_id), "model_id": model_id,
                                          "outcome": sr.outcome(bool(model_id))}
            save()
            if a.tool_variants:
                run_tool_variants(sup, a.port, model_id, rec, save)
            for task in [t for t in a.tasks.split(",") if t]:
                sup.check()
                rec.setdefault("tasks", {})[task] = task_probe(sup, out, task, a.port, a.context, a.task_timeout_s)
                save()
            if not a.skip_basic:
                sup.check()
                rec["probes"]["P2_chat"] = chat_probe(sup, a.port, model_id)
                save()
                sup.check()
                rec["probes"]["P3_tool_call"] = tool_probe(sup, "P3", a.port, model_id,
                                                           {"max_tokens": 512,
                                                            "chat_template_kwargs": {"enable_thinking": False}})
                save()
                if not a.skip_hermes:
                    sup.check()
                    rec["probes"]["P4_hermes"] = hermes_probe(sup, out, a.port, model_id, a.context)
                    save()
        except sr.SupervisorAbort as e:
            rec["abort"] = str(e)
        except Exception as e:  # noqa: BLE001 - operational failure: recorded; cleanup still runs
            fatal = e
            rec["error"] = str(e)[:500]
            (out / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        finally:
            try:
                if engine is not None:
                    rec["engine_cleanup"] = sr.stop_and_verify_engine(engine, a.port)
            finally:
                if sup is not None:
                    sup.close()
    finally:
        outcomes = [p.get("outcome", "error") for p in rec["probes"].values()]
        outcomes += [t.get("outcome", "error") for t in rec.get("tasks", {}).values()]
        status = sr.run_status(outcomes, aborted=bool(sup and sup.abort_reasons), fatal_error=fatal)
        # engine launched but no cleanup record (e.g. stop raised a BaseException) -> [None] -> unclean
        verdict = sr.cleanup_verdict(sup, [rec.get("engine_cleanup")] if engine is not None else [])
        rec.update(status=status, ended=utc())
        enrich = (lambda: rec.update(supervisor={**sup.summary(), "policy": dataclasses.asdict(policy)})) if sup else None
        sr.finish_run(verdict, me, rec, out, save, sup, [engine] if engine is not None else [], enrich=enrich)
    print(json.dumps({k: rec[k] for k in ("status", "exit_code", "cleanup_ok", "cleanup", "launch_s", "probes", "error", "abort")
                      if k in rec},
                     indent=1, default=str)[:6000])
    return rec["exit_code"]


if __name__ == "__main__":
    try:
        code = main()
    except BaseException:  # noqa: BLE001 - an escaped exception must never exit 1 (= model-negative)
        traceback.print_exc()
        code = sr.EXIT_FAILED
    sys.exit(code)
