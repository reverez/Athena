"""hermeslab: one entry point for the supervised local autonomous system.

  hermeslab status                      readiness: models, runtimes, RAM admission, session, lease, tasks
  hermeslab start [--model qwen|gemma]  start a supervised inference session (reused until idle/stop)
  hermeslab stop                        stop the session and every owned engine process
  hermeslab ask "question"              one question to the loaded (or default) model
  hermeslab chat                        multi-turn chat with the local model
  hermeslab agent                       Hermes's own interactive agent, wired to the local session
  hermeslab task submit ...             create (and optionally run) an autonomous task
  hermeslab task list|show|run|resume|approve|cancel|recover|apply
  hermeslab models                      model registry
  hermeslab workflows                   available workflows
  hermeslab selftest                    offline regression tests (no inference)
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import psutil

from . import __version__, context, lease, recovery, registry, session, tasks, verification, workflows
from .engine import engines_running, port_free
from .paths import DEFAULT_PORT, ROOT, SCRIPTS, STATE, TASKS, ensure_state

import resource_supervisor as rs  # noqa: E402


def echo(msg=""):
    print(msg, flush=True)


# ---------------------------------------------------------------------------- status
def cmd_status(a):
    ensure_state()
    checks = []

    def check(name, ok, detail):
        checks.append((name, ok, detail))

    reg = registry.models()
    for key, spec in reg.items():
        if spec.get("status") != "verified":
            check(f"model {key}", None, spec["status"])
            continue
        path = ROOT / spec["path"]
        check(f"model {key}", path.exists(), f"{spec['engine']}, {spec['path']}")
    check("strata runtime", (ROOT / "runtimes" / "strata-0.2.24" / "control" / "strata.py").exists(), "0.2.24")
    check("inferssd runtime", len(list((ROOT / "runtimes").rglob("inferssd.exe"))) == 1, "native")
    try:
        from .hermes import hermes_python
        check("hermes agent", hermes_python().exists(), "managed venv in config/hermes-home")
    except RuntimeError as e:
        check("hermes agent", False, str(e))
    check("git bash (Hermes terminal)", Path(r"C:\Program Files\Git\bin\bash.exe").exists(), "")
    free = psutil.virtual_memory().available / 2**30
    adm = rs.admit_ram_budget(free, 65536)
    check("RAM for Qwen 64K", adm["selected_gib"] is not None and free >= 12,
          f"{free:.1f} GiB free; admission -> {adm['selected_gib']} GiB budget" if adm["selected_gib"] else adm["reason"])
    check("RAM for Gemma", free >= 8, f"{free:.1f} GiB free (needs 8)")
    disk = shutil.disk_usage(ROOT).free / 2**30
    check("free disk", disk >= 20, f"{disk:.0f} GiB")
    gpu = rs.gpu_reading()
    check("GPU", gpu.get("gpu_temp_c") is not None and gpu["gpu_temp_c"] < 83,
          f"{gpu.get('gpu_temp_c')} C, {gpu.get('gpu_mem_used_mib')} MiB used" if gpu.get("gpu_temp_c") else gpu.get("gpu_note"))
    s = session.current()
    h = lease.holder()
    others = [e for e in engines_running()]
    sess_txt = f"{s['status']} {s['model']} on :{s['port']}" if s else "none"
    if s and s.get("status") == "ready":
        if s.get("ram_budget_gib"):
            sess_txt += f", RAM budget {s['ram_budget_gib']} GiB"
        sess_txt += f", ready since {s.get('ready_at')}"
        act = s.get("activity") or {}
        if act:
            sess_txt += f"; {act.get('reason')}, clients {act.get('clients')}"
    elif s and s.get("status") in ("stopped", "failed", "lost") and s.get("reason"):
        sess_txt += f" ({s['reason']})"
    check("session", True if not s or s["status"] in ("ready", "stopped", "failed") else s["status"] != "lost", sess_txt)
    rec = recovery.inspect()
    check("recovery barrier", not rec["present"], recovery.summary(rec))
    if s and s.get("recovery_required"):
        check("last session cleanup", False, "not proven: " + "; ".join(s.get("cleanup_problems") or []))
    check("inference lease", True, f"held by {h['purpose']} pid {h['owner']['pid']}" if h else "free")
    check("engines", True, ", ".join(f"{e['name']}:{e['pid']}" for e in others) or "none running")
    ts = tasks.all_tasks()
    counts = {}
    for t in ts:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
    check("tasks", True, ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none")
    if a.json:
        echo(json.dumps([{"check": n, "ok": o, "detail": d, **({"recovery": rec} if n == "recovery barrier" else {})}
                         for n, o, d in checks], indent=2, default=str))
        return 0
    echo(f"Hermes-Lab {__version__}  ({ROOT})")
    for n, o, d in checks:
        mark = "ok " if o else ("-- " if o is None else "!! ")
        echo(f"  {mark}{n:26} {d}")
    ready = all(o for n, o, d in checks if o is not None and n.startswith(("model", "strata", "inferssd", "hermes", "free disk",
                                                                          "recovery barrier")))
    echo(f"\nready to start: {'yes' if ready else 'no'}")
    if rec["present"]:
        echo("\n" + recovery.instructions(rec))
    return 0 if ready else 1


# ---------------------------------------------------------------------------- sessions
def cmd_start(a):
    s = session.start(registry.resolve(a.model), context=a.context, port=a.port, idle_minutes=a.idle_minutes,
                      max_hours=a.max_hours, ram_budget=a.ram_budget_gib, echo=echo)
    echo(f"ready: {s['model']} ({s['model_id']}) on 127.0.0.1:{s['port']}, context {s['context']}, "
         f"idle stop after {s['idle_timeout_s'] / 60:.0f} min")
    return 0


def cmd_stop(a):
    s = session.stop(echo=echo)
    if not s:
        echo("no session")
    return 0


def _session_for(a):
    s = session.ready()
    if s and (not a.model or registry.resolve(a.model) == s["model"]):
        return s
    return session.ensure(a.model or "qwen", context=65536, echo=echo)


def cmd_ask(a):
    s = _session_for(a)
    text, usage, secs = session.chat([{"role": "user", "content": " ".join(a.text)}], max_tokens=a.max_tokens)
    echo(text.strip())
    echo(f"\n[{s['model']} {usage.get('completion_tokens', '?')} tokens in {secs:.1f} s]")
    return 0


def cmd_chat(a):
    s = _session_for(a)
    echo(f"chatting with {s['model']} (local, loopback). /exit to leave, /reset to clear.")
    history = [{"role": "system", "content": "You are a helpful local assistant running entirely on this laptop."}]
    while True:
        try:
            line = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if line in ("/exit", "/quit"):
            break
        if line == "/reset":
            history = history[:1]
            continue
        if not line:
            continue
        history.append({"role": "user", "content": line})
        text, usage, secs = session.chat(history, max_tokens=a.max_tokens)
        history.append({"role": "assistant", "content": text})
        echo(f"{s['model']}> {text.strip()}\n[{usage.get('completion_tokens', '?')} tokens, {secs:.1f} s]")
    return 0


def cmd_agent(a):
    from . import hermes
    s = session.ensure("qwen", context=65536, echo=echo)
    ws = Path(a.workspace).resolve() if a.workspace else STATE / "agent-workspace"
    ws.mkdir(parents=True, exist_ok=True)
    echo(f"Hermes agent on {s['model']} in {ws}. Hermes's own approvals apply."
         + (" Continuing the most recent conversation." if a.resume else ""))
    echo(hermes.NO_FALLBACK_NOTE + f' To resume later, use  hermeslab agent --continue --workspace "{ws}".')
    echo("Direct interactive mode leaves Hermes's completion claims unverified.")
    try:
        return hermes.interactive(s, ws, STATE / "agent-home", resume=a.resume, echo=echo)
    finally:
        echo("Independent verification was not performed for this conversation.")


# ---------------------------------------------------------------------------- tasks
def submit_spec_kit(a):
    from factory import mapping, speckit

    if a.workflow:
        raise RuntimeError("--draft selects the project workflow")
    if not a.source or a.mode == "autonomous" or a.max_turns < 1:
        raise RuntimeError("--draft needs --source, plan or supervised mode, and a positive --max-turns")
    source, feature = Path(a.source).resolve(), Path(a.draft).resolve()
    try:
        relative = feature.relative_to(source)
    except ValueError as e:
        raise RuntimeError("--draft must be inside the copied --source project") from e
    if any(part.lower() in tasks.SKIP_DIRS or part.lower().startswith(".hermeslab") for part in relative.parts):
        raise RuntimeError("--draft is in a folder excluded from the task workspace")
    try:
        for name in ("spec.md", "plan.md", "tasks.md"):
            document = feature / name
            if document.resolve().parent != feature or document.stat().st_size > tasks.MAX_FILE_BYTES:
                raise ValueError(f"{name} must be a local document that fits in the task workspace")
        draft = mapping.to_draft(speckit.read_feature(feature), accept=a.accept or [], mode=a.mode,
                                 self_check=a.self_check, max_agent_turns=a.max_turns,
                                 spec_prefix=relative.as_posix())
    except (OSError, ValueError) as e:
        raise RuntimeError(f"invalid Spec Kit draft: {e}") from e
    return tasks.create(draft["objective"], draft["workflow"], draft["steps"], mode=draft["mode"],
                        source=source, acceptance=draft["acceptance"], criteria=[*draft["criteria"], *(a.criterion or [])],
                        permissions=draft["permissions"], verifier_script=a.verification_script,
                        verifier_format=a.verification_format)


def cmd_submit(a):
    if a.self_check and a.verification_script:
        raise RuntimeError("choose --self-check or --verification-script, not both")
    if a.draft:
        t = submit_spec_kit(a)
    else:
        if not a.workflow:
            raise RuntimeError("--workflow is required with --objective")
        acceptance = [{"kind": "command", "command": c, "description": c} for c in a.accept or []]
        steps = workflows.build(a.workflow, a.objective, acceptance, bool(a.source),
                                self_check=a.self_check)
        t = tasks.create(a.objective, a.workflow, steps, mode=a.mode, source=a.source, acceptance=acceptance,
                         criteria=a.criterion or [], permissions={"max_agent_turns": a.max_turns},
                         verifier_script=a.verification_script, verifier_format=a.verification_format)
    echo(f"created {t['id']} ({t['workflow']}, {t['mode']}) with {len(t['steps'])} steps")
    if a.run:
        return _run(t["id"], a.detach, a.stop_after)
    echo(f"run it with: hermeslab task run {t['id']}")
    return 0


def _run(task_id, detach=False, stop_after=False):
    if detach:
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        log = (TASKS / task_id / "runner.log").open("a", encoding="utf-8")
        cmd = [sys.executable, "-B", "-m", "hermeslab", "task", "run", task_id] + (["--stop-after"] if stop_after else [])
        subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags)
        echo(f"running {task_id} in the background; follow with: hermeslab task show {task_id}")
        return 0
    from . import runner
    t = runner.run(task_id, echo=echo, stop_session_after=stop_after)
    return 0 if t["status"] in ("done", "awaiting-approval") else 1


def cmd_list(a):
    ts = tasks.all_tasks()
    if not ts:
        echo("no tasks")
    for t in ts[-a.limit:]:
        done = sum(1 for s in t["steps"] if s["status"] == "done")
        echo(f"{t['id']}  {t['status']:17} {t['workflow']:17} {done}/{len(t['steps'])} steps  {t['objective'][:60]}")
    return 0


def cmd_show(a):
    t = tasks.load(a.id)
    if a.json:
        echo(json.dumps(t, indent=2))
        return 0
    echo(f"{t['id']}  {t['status']}  ({t['workflow']}, mode {t['mode']})")
    echo(f"objective: {t['objective']}")
    if t.get("source"):
        echo(f"source: {t['source']} (never modified; work happens in {t['workspace']})")
    for c in t["acceptance"]:
        echo(f"accept: {c['description']}")
    for s in t["steps"]:
        r = s.get("result") or {}
        bits = [f"model {s['model']}" if s.get("model") else "", f"attempt {s['attempts']}" if s["attempts"] else "",
                r.get("reason") or r.get("error") or ""]
        echo(f"  [{s['status']:8}] {s['id']:12} {s['title']}  " + "  ".join(b for b in bits if b))
    if t["status"] == "done":
        structured = (t.get("independent_check") or {}).get("format") == verification.FORMAT
        verified = structured and tasks.reviewed_candidate_matches(t)
        echo("completion: independently verified" if verified else "completion: requirement claims are unverified")
    if t.get("error"):
        echo(f"error: {t['error']}")
    for w in t.get("warnings", []):
        echo(f"warning: {w}")
    if t.get("awaiting_gate") and t["status"] == "awaiting-approval":
        echo(f"awaiting approval: {t['awaiting_gate']} -> hermeslab task approve {t['id']}")
    d = TASKS / t["id"] / "deliverables"
    files = sorted(p.name for p in d.iterdir()) if d.exists() else []
    echo(f"deliverables ({d}): {', '.join(files) or 'none yet'}")
    echo("recent events:")
    for e in tasks.events(t["id"], tail=a.events):
        echo(f"  {e['utc']} {e['step'] or '-':10} {e['event']} {json.dumps(e['detail']) if e['detail'] else ''}"[:200])
    return 0


def cmd_run(a):
    t = tasks.load(a.id)
    if t["status"] == "running" and t.get("runner"):
        from . import ownership
        if ownership.alive(t["runner"]):
            echo(f"{a.id} is already running (pid {t['runner']['pid']})")
            return 1
    if t["status"] in ("interrupted", "needs-review", "failed") and not a.retry_failed:
        if t["status"] != "interrupted":
            echo(f"{a.id} is {t['status']}; use --retry-failed to re-run its failed steps")
            return 1
    if a.retry_failed:
        for s in t["steps"]:
            if s["status"] == "failed":
                s.update(status="pending", attempts=max(0, s["max_attempts"] - 1))
        t["status"], t["error"] = "queued", None
        tasks.save(t)
    (TASKS / a.id / "cancel").unlink(missing_ok=True)
    return _run(a.id, a.detach, a.stop_after)


def cmd_approve(a):
    t = tasks.load(a.id)
    if t["status"] != "awaiting-approval":
        echo(f"{a.id} is {t['status']}, not awaiting approval")
        return 1
    t.setdefault("approved_gates", []).append(t.pop("awaiting_gate"))
    t["status"] = "queued"
    tasks.save(t)
    tasks.event(t, None, "approved", t["approved_gates"][-1])
    echo(f"approved {t['approved_gates'][-1]}")
    return _run(a.id, a.detach, False) if not a.no_run else 0


def cmd_cancel(a):
    t = tasks.load(a.id)
    tasks.request_cancel(a.id)
    from . import ownership
    if t["status"] in ("running",) and ownership.alive(t.get("runner")):
        echo(f"cancellation requested; the runner stops the current step and marks {a.id} cancelled")
    elif t["status"] not in tasks.TERMINAL:
        t["status"] = "cancelled"
        tasks.save(t)
        tasks.event(t, None, "cancelled", "cancelled while not running")
        echo(f"{a.id} cancelled")
    return 0


def cmd_recover(a):
    changed = tasks.recover_all()
    s = session.current()
    if s and s["status"] == "lost":
        session.recover(echo=echo)
    echo(f"interrupted tasks marked resumable: {changed or 'none'}")
    info = recovery.inspect()
    if info["present"]:
        echo(recovery.instructions(info))
    for tid in changed:
        echo(f"  resume with: hermeslab task run {tid}")
    return 0


def cmd_apply(a):
    t = tasks.load(a.id)
    if not t.get("source"):
        echo("task has no source folder")
        return 1
    if t["status"] != "done":
        echo(f"task is {t['status']}; only done tasks can be applied")
        return 1
    if t.get("independent_check") and not tasks.reviewed_candidate_matches(t):
        echo("refusing: independent evidence or evaluated bytes changed after verification")
        return 1
    changed = json.loads((TASKS / a.id / "deliverables" / "changed-files.json").read_text(encoding="utf-8"))
    src, ws, base = Path(t["source"]), Path(t["workspace"]), TASKS / a.id / "baseline"
    conflicts = []
    for c in changed:  # refuse if the source changed since the task copied it
        cur, orig = src / c["path"], base / c["path"]
        if cur.exists() != orig.exists() or (cur.exists() and cur.read_bytes() != orig.read_bytes()):
            conflicts.append(c["path"])
    echo(f"{len(changed)} file(s) to apply to {src}:")
    for c in changed:
        echo(f"  {c['status']}: {c['path']}")
    if conflicts:
        echo(f"refusing: the source changed since the task started: {conflicts}")
        return 1
    if not a.yes:
        echo("re-run with --yes to write these files into the source folder")
        return 0
    for c in changed:
        dest = src / c["path"]
        if c["status"] == "removed":
            dest.unlink(missing_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ws / c["path"], dest)
    tasks.event(t, None, "applied", {"files": len(changed)})
    echo("applied")
    return 0


# ---------------------------------------------------------------------------- misc
def cmd_models(a):
    for k, v in registry.models().items():
        echo(f"{k:18} {v['status']:24} {v.get('engine') or '-':9} roles: {', '.join(v.get('roles', []))}")
        if v.get("note"):
            echo(f"{'':18} {v['note']}")
    return 0


def cmd_workflows(a):
    for k, v in workflows.WORKFLOWS.items():
        echo(f"{k:18} {v}")
    return 0


def cmd_selftest(a):
    tests = ["Test-HermesLabRuntime.py", "Test-SessionActivity.py", "Test-ResourceSupervisor.py", "Test-LauncherOwnership.py",
             "Test-MultiFileTask.py", "Test-RepairRoutingState.py", "Test-RestrictedStatements.py",
             "Test-RoutedReplay.py", "Test-RiefPrimaryBatch.py", "Test-HermesAuxiliaryRoutes.py"]
    bad = 0
    for t in tests:
        r = subprocess.run([sys.executable, "-B", str(SCRIPTS / t)], cwd=ROOT, capture_output=True, text=True)
        last = (r.stdout.strip().splitlines() or ["(no output)"])[-1]
        echo(f"  {'ok ' if r.returncode == 0 else '!! '}{t:32} {last}")
        bad += r.returncode != 0
    echo("all passed" if not bad else f"{bad} failed")
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hermeslab", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("status")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_status)
    p = sub.add_parser("start")
    p.add_argument("--model", default="qwen")
    p.add_argument("--context", type=int)
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--ram-budget-gib", default="auto")
    p.add_argument("--idle-minutes", type=float, default=20)
    p.add_argument("--max-hours", type=float, default=4)
    p.set_defaults(fn=cmd_start)
    sub.add_parser("stop").set_defaults(fn=cmd_stop)
    p = sub.add_parser("ask")
    p.add_argument("text", nargs="+")
    p.add_argument("--model")
    p.add_argument("--max-tokens", type=int, default=800)
    p.set_defaults(fn=cmd_ask)
    p = sub.add_parser("chat")
    p.add_argument("--model")
    p.add_argument("--max-tokens", type=int, default=800)
    p.set_defaults(fn=cmd_chat)
    p = sub.add_parser("agent")
    p.add_argument("--workspace")
    p.add_argument("--continue", dest="resume", action="store_true",
                   help="resume the most recent Hermes conversation in the agent profile")
    p.set_defaults(fn=cmd_agent)
    sub.add_parser("models").set_defaults(fn=cmd_models)
    sub.add_parser("workflows").set_defaults(fn=cmd_workflows)
    sub.add_parser("selftest").set_defaults(fn=cmd_selftest)

    tp = sub.add_parser("task").add_subparsers(dest="tcmd", required=True)
    p = tp.add_parser("submit")
    p.add_argument("--workflow", choices=list(workflows.WORKFLOWS), help="workflow for an objective submission")
    task_input = p.add_mutually_exclusive_group(required=True)
    task_input.add_argument("--objective")
    task_input.add_argument("--draft", help="Spec Kit feature folder within the --source project")
    p.add_argument("--source", help="folder to copy into the task workspace (never modified)")
    p.add_argument("--accept", action="append", help="acceptance command, e.g. \"python -B -m unittest -v\"")
    p.add_argument("--criterion", action="append", help="extra acceptance criterion in words")
    p.add_argument("--verification-script", help="reviewed Python check file outside the copied source project")
    p.add_argument("--verification-format", choices=(verification.FORMAT,),
                   help="require assertion receipts from reviewed unittest.TestCase tests")
    p.add_argument("--mode", choices=("plan", "supervised", "autonomous"), default="supervised")
    p.add_argument("--max-turns", type=int, default=14)
    p.add_argument("--self-check", action="store_true",
                   help="experimental: after verify, an agent step writes one check per written requirement and "
                        "fixes failures; its changes are kept only if everything then passes")
    p.add_argument("--run", action="store_true")
    p.add_argument("--detach", action="store_true")
    p.add_argument("--stop-after", action="store_true", help="stop the session when the task ends")
    p.set_defaults(fn=cmd_submit)
    p = tp.add_parser("list")
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(fn=cmd_list)
    p = tp.add_parser("show")
    p.add_argument("id")
    p.add_argument("--json", action="store_true")
    p.add_argument("--events", type=int, default=12)
    p.set_defaults(fn=cmd_show)
    for name in ("run", "resume"):
        p = tp.add_parser(name)
        p.add_argument("id")
        p.add_argument("--detach", action="store_true")
        p.add_argument("--retry-failed", action="store_true")
        p.add_argument("--stop-after", action="store_true")
        p.set_defaults(fn=cmd_run)
    p = tp.add_parser("approve")
    p.add_argument("id")
    p.add_argument("--detach", action="store_true")
    p.add_argument("--no-run", action="store_true")
    p.set_defaults(fn=cmd_approve)
    p = tp.add_parser("cancel")
    p.add_argument("id")
    p.set_defaults(fn=cmd_cancel)
    tp.add_parser("recover").set_defaults(fn=cmd_recover)
    p = tp.add_parser("apply")
    p.add_argument("id")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(fn=cmd_apply)
    a = ap.parse_args(argv)
    try:
        return a.fn(a) or 0
    except (RuntimeError, TimeoutError, lease.LeaseBusy) as e:
        echo(f"error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
