"""WP-04 load canary for Qwen3.6-35B-A3B UD-Q4_K_XL on InferSSD (candidate model, not in the verified registry).

Reuses hermeslab's lease, Engine (InferSSD launch), ownership cleanup, the resource supervisor (same tick pattern as
hermeslab/daemon.py) and hermes.run_agent. Probes, each independently checked:
  P1 /v1/models answers; P2 exact-answer chat; P3 OpenAI tool call with exact arguments and a follow-up answer;
  P4 one Hermes one-shot that must use the terminal, verified from the file it writes.
Receipt: experiments/qwen36-canary-<stamp>/canary.json (+ telemetry.jsonl, launch.log, hermes step dir).
Run: runtimes/strata-0.2.24/control/python/python.exe -B scripts/Invoke-Qwen36Canary.py [--host-budget-mib N]
"""
import argparse
import dataclasses
import json
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psutil  # noqa: E402

from hermeslab import hermes, lease, ownership  # noqa: E402
from hermeslab.engine import Engine, engines_running  # noqa: E402
from hermeslab.paths import stamp, utc  # noqa: E402
import resource_supervisor as rs  # noqa: E402

MODEL = "models/qwen36-35b-a3b/Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf"
EXPECTED_SIZE = 22360456160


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


TOOLS = [{"type": "function", "function": {"name": "add", "description": "Add two integers.",
          "parameters": {"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                         "required": ["a", "b"]}}}]


def run_tree(cmd, log, timeout_s):
    """Run the harness; on timeout terminate its whole owned process tree (Hermes and its tools), not just the root.
    2026-12-05 trial: subprocess.run(timeout=) killed only the harness and left two Hermes processes running."""
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    root = psutil.Process(proc.pid)
    owned = {proc.pid: ownership.identity(root)}
    deadline = time.monotonic() + timeout_s
    while proc.poll() is None:
        ownership.collect_descendants(root, owned)
        if time.monotonic() > deadline:
            ownership.terminate_owned(list(owned.values()))
            return "timeout"
        time.sleep(0.5)
    ownership.terminate_owned([r for r in owned.values() if ownership.still_ours(r) is not None])
    return proc.returncode


def run_tool_variants(port, model_id, rec, supervised):
    """P3 variants: forced tool choice with thinking off, and auto tool choice with thinking on."""
    variants = {"P3_required_nothink": {"tool_choice": "required", "chat_template_kwargs": {"enable_thinking": False},
                                        "max_tokens": 512},
                "P3_auto_think": {"tool_choice": "auto", "max_tokens": 3072}}
    for name, extra in variants.items():
        msgs = [{"role": "user", "content": "Use the add tool to add 1234 and 5678, then tell me the result."}]
        body = {"model": model_id, "messages": msgs, "tools": TOOLS, "temperature": 0, **extra}
        r = {}
        try:
            data, sec = supervised(name, lambda: post(port, body))
            m = data["choices"][0]["message"]
            calls = m.get("tool_calls") or []
            r = {"seconds_call": sec, "finish_reason": data["choices"][0].get("finish_reason"), "raw_tool_calls": calls,
                 "content": (m.get("content") or "")[:300], "usage": data.get("usage")}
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
                data, sec2 = supervised(name + "b", lambda: post(port, body2))
                final = data["choices"][0]["message"].get("content") or ""
                r.update(seconds_answer=sec2, answer=final[:300], answer_ok="6912" in final.replace(",", ""))
            r["pass"] = bool(ok and r.get("answer_ok"))
        except Exception as e:  # noqa: BLE001 - a probe failure is a result, not a crash
            r.update(error=repr(e)[:300]); r["pass"] = False
        rec["probes"][name] = r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18082)
    ap.add_argument("--context", type=int, default=65536)
    ap.add_argument("--host-budget-mib", type=int)
    ap.add_argument("--skip-hermes", action="store_true")
    ap.add_argument("--skip-basic", action="store_true", help="skip P2-P4 (keep P1)")
    ap.add_argument("--tool-variants", action="store_true", help="P3 with tool_choice=required, and with thinking on")
    ap.add_argument("--task-timeout-s", type=int, default=1500)
    ap.add_argument("--tasks", default="", help="comma-separated benchmarks/multifile tasks via Test-HermesMultiFileTask.py")
    a = ap.parse_args()

    out = ROOT / "experiments" / f"qwen36-{'trial' if a.tasks else 'canary'}-{stamp()}"
    out.mkdir(parents=True)
    rec = {"model": MODEL, "engine": "inferssd", "context": a.context, "port": a.port, "started": utc(), "probes": {},
           "status": "running"}

    def save():
        rs.write_atomic(out / "canary.json", rec)

    model = ROOT / MODEL
    if model.stat().st_size != EXPECTED_SIZE:
        sys.exit("model size mismatch; refuse")
    if engines_running():
        sys.exit(f"engine already running: {engines_running()}")
    avail = psutil.virtual_memory().available / 2**30
    # Host expert cache: leave the 3.5 GiB reserve plus ~4.5 GiB for dense/runtime/KV/Hermes overhead.
    budget = a.host_budget_mib or int(max(0, min(8.0, avail - 3.5 - 4.5)) * 1024)
    rec["admission"] = {"available_gib": round(avail, 2), "host_budget_mib": budget}
    if budget < 1024:
        rec["status"] = "refused: insufficient free RAM"
        save()
        sys.exit(rec["status"])

    me = ownership.me()
    lease.acquire("canary:qwen3.6-35b-a3b", owner=me)
    policy = rs.Policy.load(None)
    policy.max_runtime_s = 3600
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

    try:
        sets = [f"host.budget_mib={budget}"]
        rec["settings"] = sets
        engine = InferSSDEngine("qwen3.6-35b-a3b", {"engine": "inferssd", "path": MODEL}, a.context, a.port,
                                None, out, extra_sets=sets)
        t0 = time.monotonic()
        model_id = engine.start(tick=tick, timeout=1200)
        rec["launch_s"] = round(time.monotonic() - t0, 1)
        rec["model_id"] = model_id
        rec["probes"]["P1_models"] = {"pass": bool(model_id), "model_id": model_id}
        save()

        if a.tool_variants:
            run_tool_variants(a.port, model_id, rec, supervised)
            save()
        for task in [t for t in a.tasks.split(",") if t]:
            tdir = out / f"task-{task}"
            cmd = [sys.executable, "-B", str(ROOT / "scripts" / "Test-HermesMultiFileTask.py"), "--port", str(a.port),
                   "--context", str(a.context), "--output", str(tdir), "--task", task]
            tdir.mkdir()
            t1 = time.monotonic()
            with (tdir / "harness.log").open("w", encoding="utf-8") as lg:
                rc = supervised(f"task:{task}", lambda: run_tree(cmd, lg, a.task_timeout_s))
            res = json.loads((tdir / "result.json").read_text(encoding="utf-8")) if (tdir / "result.json").exists() else {}
            rec.setdefault("tasks", {})[task] = {"harness_exit": rc, "wall_s": round(time.monotonic() - t1, 1),
                                                 **{k: res.get(k) for k in ("passed", "hidden_checks_passed",
                                                    "hidden_checks_total", "agent_seconds", "hermes_exit",
                                                    "public_after_exit", "changed_files", "prompt_version")}}
            save()
        if a.skip_basic:
            rec["status"] = "completed"
            return

        # P2: exact answer, thinking off
        body = {"model": model_id, "messages": [{"role": "user", "content": "What is 17*23? Reply with only the number."}],
                "max_tokens": 64, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}}
        data, sec = supervised("P2", lambda: post(a.port, body))
        text = (data["choices"][0]["message"].get("content") or "").strip()
        rec["probes"]["P2_chat"] = {"pass": text.strip().rstrip(".") == "391", "content": text[:200], "seconds": sec,
                                    "usage": data.get("usage"), "timings": data.get("timings")}
        save()

        # P3: tool call with exact arguments, then a follow-up answer from the tool result
        tools = [{"type": "function", "function": {"name": "add", "description": "Add two integers.",
                  "parameters": {"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                                 "required": ["a", "b"]}}}]
        msgs = [{"role": "user", "content": "Use the add tool to add 1234 and 5678, then tell me the result."}]
        body = {"model": model_id, "messages": msgs, "tools": tools, "max_tokens": 512, "temperature": 0,
                "chat_template_kwargs": {"enable_thinking": False}}
        data, sec1 = supervised("P3a", lambda: post(a.port, body))
        m = data["choices"][0]["message"]
        calls = m.get("tool_calls") or []
        p3 = {"seconds_call": sec1, "finish_reason": data["choices"][0].get("finish_reason"), "raw_tool_calls": calls,
              "content": (m.get("content") or "")[:300]}
        ok_call = False
        if len(calls) == 1 and calls[0]["function"]["name"] == "add":
            try:
                args = json.loads(calls[0]["function"]["arguments"])
                ok_call = {int(args["a"]), int(args["b"])} == {1234, 5678}
            except (ValueError, KeyError, TypeError):
                ok_call = False
        p3["call_ok"] = ok_call
        if ok_call:
            msgs += [{"role": "assistant", "content": m.get("content") or "", "tool_calls": calls},
                     {"role": "tool", "tool_call_id": calls[0].get("id", "call_0"), "content": "6912"}]
            body["messages"] = msgs
            data, sec2 = supervised("P3b", lambda: post(a.port, body))
            final = data["choices"][0]["message"].get("content") or ""
            p3.update(seconds_answer=sec2, answer=final[:300], answer_ok="6912" in final.replace(",", ""))
        p3["pass"] = bool(ok_call and p3.get("answer_ok"))
        rec["probes"]["P3_tool_call"] = p3
        save()

        # P4: Hermes one-shot that must use the terminal; verified from the file it writes
        if not a.skip_hermes:
            ws = out / "p4-workspace"
            ws.mkdir()
            nums = [17, 254, 3, 998, 41, 600, 72]
            (ws / "numbers.txt").write_text("\n".join(map(str, nums)) + "\n", encoding="utf-8")
            session = {"port": a.port, "model_id": model_id, "context": a.context}
            prompt = ("In the current directory there is numbers.txt with one integer per line. Using the terminal, "
                      "compute their sum and write only that number to a new file result.txt. Then reply DONE.")
            res = supervised("P4", lambda: hermes.run_agent(prompt, session, ws, out / "p4-hermes", max_turns=6,
                                                             timeout=900))
            got = (ws / "result.txt").read_text(encoding="utf-8").strip() if (ws / "result.txt").exists() else None
            rec["probes"]["P4_hermes"] = {**{k: v for k, v in res.items() if k != "final"},
                                          "final": (res.get("final") or "")[:300], "result_txt": got,
                                          "expected": sum(nums), "pass": got == str(sum(nums))}
            save()
        rec["status"] = "completed"
    except Exception as e:  # noqa: BLE001
        rec["status"] = "failed"
        rec["error"] = str(e)
        (out / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        rec["stop"] = engine.stop() if engine is not None else None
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
        print(json.dumps({k: rec[k] for k in ("status", "launch_s", "probes", "supervisor", "error") if k in rec},
                         indent=1, default=str)[:6000])


if __name__ == "__main__":
    main()
