"""Offline tests for the hermeslab runtime: no engine, no inference, isolated temporary state.

A stub OpenAI-compatible server stands in for the model and a scripted function stands in for the
Hermes agent, so routing, gates, correction, escalation, cancellation, recovery, delivery and apply are
exercised end to end without touching real sessions or tasks.
"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

TMP = tempfile.mkdtemp(prefix="hermeslab-test-")
os.environ["HERMESLAB_STATE"] = str(Path(TMP) / "state")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hermeslab import (context, lease, ownership, paths, router, runner, sandbox, session,  # noqa: E402
                       tasks, workflows)
from hermeslab import hermes as hermes_mod  # noqa: E402
from hermeslab import __main__ as cli  # noqa: E402
REAL_RUN_AGENT = hermes_mod.run_agent

assert str(paths.STATE).startswith(TMP), "tests must use temporary state"
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        failures.append(name)


paths.ensure_state()

# ------------------------------------------------------------------ task publication ordering
# Creation is not visible to task consumers until the baseline and initial event
# exist. Failed preparation leaves non-runnable evidence for operator review.
publication_src = Path(TMP) / "publication-source"
publication_src.mkdir()
(publication_src / "main.py").write_text("print('fixture')\n", encoding="utf-8")
publication_verifier = Path(TMP) / "publication-check.py"
publication_verifier.write_text("assert True\n", encoding="utf-8")


def publication_create():
    accept = [{"kind": "command", "command": "python -c pass", "description": "fixture"}]
    steps = workflows.build("feature", "publication fixture", accept, True)
    return tasks.create("publication fixture", "feature", steps, source=str(publication_src),
                        acceptance=accept, verifier_script=str(publication_verifier))


def publication_failure(stage):
    old_dirs = set(paths.TASKS.iterdir())
    old_visible = {t["id"] for t in tasks.all_tasks()}
    try:
        with patch.object(tasks, stage, side_effect=OSError("synthetic preparation failure")):
            publication_create()
        check(f"publication {stage} propagates failure", False)
    except OSError as exc:
        check(f"publication {stage} propagates failure", "synthetic preparation" in str(exc))
    new_dirs = set(paths.TASKS.iterdir()) - old_dirs
    check(f"publication {stage} preserves incomplete directory", len(new_dirs) == 1)
    check(f"publication {stage} exposes no queued task",
          {t["id"] for t in tasks.all_tasks()} == old_visible)
    if len(new_dirs) == 1:
        incomplete = next(iter(new_dirs))
        check(f"publication {stage} leaves no runnable marker", not (incomplete / "task.json").exists())
        try:
            tasks.load(incomplete.name)
            check(f"publication {stage} direct load refused", False)
        except SystemExit:
            check(f"publication {stage} direct load refused", True)


publication_failure("snapshot")
publication_failure("event")
real_snapshot = tasks.snapshot
real_event = tasks.event
visibility = []


def observed_snapshot(task):
    visibility.append(("snapshot", task["id"] not in {t["id"] for t in tasks.all_tasks()}))
    return real_snapshot(task)


def observed_event(task, *args, **kwargs):
    visibility.append(("event", task["id"] not in {t["id"] for t in tasks.all_tasks()}))
    return real_event(task, *args, **kwargs)


with patch.object(tasks, "snapshot", side_effect=observed_snapshot), patch.object(
        tasks, "event", side_effect=observed_event):
    published = publication_create()
check("publication invisible during snapshot and event", visibility == [("snapshot", True), ("event", True)], visibility)
published_dir = paths.TASKS / published["id"]
check("publication successful task is visible", tasks.load(published["id"]) == published
      and published["id"] in {t["id"] for t in tasks.all_tasks()})
check("publication successful task has baseline and pinned verifier",
      (published_dir / "baseline" / "main.py").read_bytes() == (publication_src / "main.py").read_bytes()
      and tasks.verifier_path(published["id"]).read_bytes() == publication_verifier.read_bytes())
check("publication successful task has created event",
      [e["event"] for e in tasks.events(published["id"])] == ["created"])


# ------------------------------------------------------------------ lease and ownership
lp = paths.STATE / "lease-test.json"
rec = lease.acquire("test", path=lp)
check("lease acquired", rec["owner"] == ownership.me())
check("lease re-acquire by owner is idempotent", lease.acquire("test", path=lp)["owner"] == ownership.me())
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
import psutil  # noqa: E402
child_rec = ownership.identity(psutil.Process(child.pid))
lp.unlink()
lease.acquire("child", owner=child_rec, path=lp)
try:
    lease.acquire("me", path=lp)
    check("live foreign lease refuses", False)
except lease.LeaseBusy:
    check("live foreign lease refuses", True)
check("release by non-owner does nothing", lease.release(path=lp) is False and lp.exists())
rep = ownership.terminate_owned([child_rec])
check("terminate_owned stops a verified child", child.pid in rep["terminated"] + rep["killed"])
child.wait()
try:
    lease.acquire("me", path=lp)
    check("stale lease requires verified recovery", False)
except lease.RecoveryRequired:
    check("stale lease requires verified recovery", True)
lease.clear_stale(path=lp, engines_fn=lambda: [], port_free_fn=lambda p: True)
check("owner can acquire after explicit clearing", lease.acquire("me", path=lp)["purpose"] == "me")
check("owner releases", lease.release(path=lp) and not lp.exists())
fake = {"pid": os.getpid(), "create_time": 1.0, "name": "python.exe"}
check("terminate_owned skips a mismatched record", ownership.terminate_owned([fake])["skipped_not_ours"] == [os.getpid()])

# ------------------------------------------------------------------ sandbox
ws = Path(TMP) / "sb"
ws.mkdir()
r = sandbox.run([sys.executable, "-c", "print('hi')"], ws, log_path=ws / "a.log")
check("sandbox runs a command", r["returncode"] == 0 and "hi" in r["output_tail"], r)
r = sandbox.run([sys.executable, "-c", "raise SystemExit(3)"], ws)
check("sandbox reports exit code", r["returncode"] == 3, r)
r = sandbox.run([sys.executable, "-c", "import time; time.sleep(30)"], ws, timeout=1)
check("sandbox timeout kills", r["timed_out"] and r["seconds"] < 10, r)
# The marker is assembled at run time: Python 3.13+ echoes the -c source line in tracebacks, so a literal would match.
r = sandbox.run([sys.executable, "-c", "b = bytearray(700 * 2**20); print('alloc' + 'ated')"], ws, memory_mib=256,
                log_path=ws / "m.log")
check("sandbox memory cap enforced", r["returncode"] != 0 and "allocated" not in r["output_tail"], r)
os.environ["FAKE_API_KEY"] = "secret"
r = sandbox.run([sys.executable, "-c", "import os; print('KEY' if 'FAKE_API_KEY' in os.environ else 'clean', "
                 "os.environ.get('HTTPS_PROXY'))"], ws, log_path=ws / "e.log")
check("sandbox strips secrets and sets dead proxy", "clean" in r["output_tail"] and "127.0.0.1:1" in r["output_tail"], r)
flag = {"stop": False}
threading.Timer(1.0, lambda: flag.update(stop=True)).start()
r = sandbox.run([sys.executable, "-c", "import time; time.sleep(30)"], ws, timeout=60, cancelled=lambda: flag["stop"])
check("sandbox cancellation", r["cancelled"] and r["seconds"] < 10, r)

# ------------------------------------------------------------------ workflows and routing
for wf in workflows.WORKFLOWS:
    try:
        steps = workflows.build(wf, "x", [{"kind": "command", "command": "python -c pass", "description": ""}], True)
        ids = [s["id"] for s in steps]
        deps_ok = all(d in ids[:i] for i, s in enumerate(steps) for d in s["depends_on"])
        check(f"workflow {wf} builds a valid graph", steps[0]["kind"] == "inspect" and steps[-1]["kind"] == "deliver"
              and deps_ok, ids)
    except SystemExit as e:
        check(f"workflow {wf} builds a valid graph", False, e)
try:
    workflows.build("feature", "x", [], False)
    check("feature without source refused", False)
except SystemExit:
    check("feature without source refused", True)

qwen_loaded = {"model": "qwen-flash-next", "ram_budget_gib": 4}
gemma_loaded = {"model": "gemma-e4b", "ram_budget_gib": None}
check("verify routes deterministic", router.route({"kind": "verify"}, {})[0] == "deterministic")
check("agent routes to Qwen with RAM", router.route({"kind": "agent"}, {}, free_gib=20)[0] == "qwen-flash-next")
check("agent blocked without RAM", router.route({"kind": "agent"}, {}, free_gib=5)[0] is None)
check("bounded generate uses loaded Gemma",
      router.route({"kind": "generate", "bounded": True}, {}, loaded=gemma_loaded, free_gib=9, prompt_chars=1000)[0] == "gemma-e4b")
check("generate prefers loaded Qwen",
      router.route({"kind": "generate", "bounded": True}, {}, loaded=qwen_loaded, free_gib=6, prompt_chars=1000)[0] == "qwen-flash-next")
check("bounded generate picks Gemma when nothing loaded and RAM is short for Qwen",
      router.route({"kind": "generate", "bounded": True}, {}, free_gib=10, prompt_chars=1000)[0] == "gemma-e4b")
check("large generate picks Qwen", router.route({"kind": "generate", "bounded": True}, {}, free_gib=20,
                                                 prompt_chars=90000)[0] == "qwen-flash-next")
check("escalation gemma -> qwen", router.escalate("gemma-e4b") == "qwen-flash-next" and router.escalate("qwen-flash-next") is None)

# ------------------------------------------------------------------ stub model server
REPLIES = []
PROMPTS = []


class Stub(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send({"data": [{"id": "stub-model"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        PROMPTS.append(body["messages"])
        text = REPLIES.pop(0) if REPLIES else "x" * 300
        finish = "stop"
        if isinstance(text, tuple):
            text, finish = text
        self._send({"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": finish}],
                    "usage": {"completion_tokens": 10}})


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
threading.Thread(target=server.serve_forever, daemon=True).start()
FAKE = {"status": "ready", "model": "qwen-flash-next", "model_id": "stub-model", "port": server.server_address[1],
        "context": 65536, "ram_budget_gib": 4}
ensured = []
session.ready = lambda: dict(FAKE)
session.current = lambda strict=False: dict(FAKE)
session.ensure = lambda model, context=None, echo=None, **kw: (ensured.append(model), FAKE.update(model=model), dict(FAKE))[-1]
router.admissible = lambda model, context, free_gib=None, loaded=None: (True, "test")
quiet = lambda *a, **k: None  # noqa: E731

owner = ownership.me()
session_receipt = Path(TMP) / "owned-session"
session_receipt.mkdir()
paths.write_json(session_receipt / "receipt.json", {"cleanup_ok": True, "lease_released": True})
owned = {**FAKE, "daemon": owner, "receipt_dir": str(session_receipt)}
with patch.object(session, "current", return_value=owned), patch.object(
        session, "stop_if_unattached", return_value={**owned, "status": "stopped"}) as stop:
    cleanup = runner._finish_owned_session([], quiet)
    check("evaluation leaves a borrowed session running", not stop.called and "ok" not in cleanup)
    cleanup = runner._finish_owned_session([{**owner, "create_time": owner["create_time"] - 1}], quiet)
    check("evaluation records unverified cleanup when its daemon state is replaced",
          not stop.called and cleanup["ok"] is False)
    cleanup = runner._finish_owned_session([owner], quiet)
    check("evaluation verifies the receipt of the daemon it started", stop.called and cleanup["ok"] is True)

# doc workflow end to end
src = Path(TMP) / "proj"
(src / "pkg").mkdir(parents=True)
(src / ".git").mkdir()
(src / ".git" / "HEAD").write_text("ref", encoding="utf-8")
(src / "README.md").write_text("# Demo\nA tiny demo project about interval coverage.\n", encoding="utf-8")
(src / "pkg" / "__init__.py").write_text("", encoding="utf-8")
(src / "pkg" / "calc.py").write_text("def double(x):\n    return x + x + 1\n", encoding="utf-8")
(src / "test_calc.py").write_text("import unittest\nfrom pkg.calc import double\n\n\nclass T(unittest.TestCase):\n"
                                  "    def test_double(self):\n        self.assertEqual(double(3), 6)\n", encoding="utf-8")
steps = workflows.build("doc", "Document the calc module", [], True)
t = tasks.create("Document the calc module", "doc", steps, source=str(src))
check("workspace copy skips .git", not (Path(t["workspace"]) / ".git").exists() and (Path(t["workspace"]) / "pkg" / "calc.py").exists())
REPLIES[:] = ["# Calc\n" + "The double function returns twice its input. " * 10]
t = runner.run(t["id"], echo=quiet)
check("doc workflow completes", t["status"] == "done", t.get("error"))
check("doc deliverable written", (paths.TASKS / t["id"] / "deliverables" / "document.md").exists())
check("doc step routed and recorded", t["steps"][1]["model"] in ("gemma-e4b", "qwen-flash-next") and t["steps"][1]["route_reason"])
check("generate prompt includes source file contents", "return x + x + 1" in PROMPTS[-1][-1]["content"])

# a cut-off generation is continued (bounded) and flagged if still cut off
steps = workflows.build("doc", "Document the calc module", [], True)
t = tasks.create("Document the calc module", "doc", steps, source=str(src))
REPLIES[:] = [("# Part one " + "a" * 150, "length"), (" part two " + "b" * 100, "stop")]
t = runner.run(t["id"], echo=quiet)
doc = (paths.TASKS / t["id"] / "deliverables" / "document.md").read_text(encoding="utf-8")
check("truncated generation is continued", t["status"] == "done" and "part two" in doc
      and t["steps"][1]["result"]["continuations"] == 1 and not t["steps"][1]["result"]["truncated"], t["steps"][1]["result"])

# plan workflow with one invalid reply then a valid JSON plan
steps = workflows.build("plan", "Plan a CSV export feature", [], True)
t = tasks.create("Plan a CSV export feature", "plan", steps, source=str(src))
REPLIES[:] = ["not json", json.dumps({"steps": [
    {"title": "Add exporter", "kind": "agent", "instructions": "write pkg/export.py", "depends_on": []},
    {"title": "Document it", "kind": "generate", "instructions": "README section", "depends_on": [0]}]})]
t = runner.run(t["id"], echo=quiet)
plan = json.loads((paths.TASKS / t["id"] / "deliverables" / "plan.json").read_text(encoding="utf-8"))
check("plan workflow retries invalid JSON and writes the plan", t["status"] == "done" and len(plan) == 2,
      t["steps"][1].get("result"))

# project workflow in supervised mode: decomposition inserted, then approval gate
steps = workflows.build("project", "Add an export feature", [{"kind": "command", "command": "python -B -m unittest -q",
                                                              "description": ""}], True)
t = tasks.create("Add an export feature", "project", steps, mode="supervised", source=str(src),
                 acceptance=[{"kind": "command", "command": "python -B -m unittest -q", "description": "tests"}])
REPLIES[:] = [json.dumps({"steps": [{"title": "Write exporter", "kind": "agent", "instructions": "do it", "depends_on": []},
                                    {"title": "Write docs", "kind": "generate", "instructions": "doc", "depends_on": [0]}]})]
t = runner.run(t["id"], echo=quiet)
ids = [s["id"] for s in t["steps"]]
verify = next(s for s in t["steps"] if s["id"] == "verify")
check("project decomposition inserts stages before verify", ids == ["inspect", "decompose", "d1", "d2", "verify", "deliver"]
      and set(verify["depends_on"]) == {"d1", "d2"} and verify["fixes"] == "d1", ids)
check("supervised mode pauses for decomposition approval", t["status"] == "awaiting-approval" and t["awaiting_gate"] == "decomposition")

# tdd-fix with a scripted agent: first attempt wrong, correction loop, second attempt right
calls = []


def fake_agent(prompt, sess, workspace, step_dir, max_turns=14, toolsets=("terminal",), timeout=2400, cancelled=None):
    calls.append(prompt)
    body = "def double(x):\n    return x * 3\n" if len(calls) == 1 else "def double(x):\n    return x * 2\n"
    (Path(workspace) / "pkg" / "calc.py").write_text(body, encoding="utf-8")
    return {"returncode": 0, "timed_out": False, "cancelled": False, "seconds": 0.1, "tool_calls": [{}],
            "tool_results": 1, "final": "changed pkg/calc.py"}


hermes_mod.run_agent = fake_agent
accept = [{"kind": "command", "command": "python -B -m unittest -q", "description": "unit tests"}]
steps = workflows.build("tdd-fix", "Fix double", accept, True, self_check=False)
t = tasks.create("Fix double", "tdd-fix", steps, mode="autonomous", source=str(src), acceptance=accept)
t = runner.run(t["id"], echo=quiet)
impl = next(s for s in t["steps"] if s["id"] == "implement")
check("tdd-fix: baseline red is informational", t["steps"][1]["result"]["all_passed"] is False)
check("tdd-fix: correction loop re-runs the agent with feedback", len(calls) == 2 and "did not pass verification" in calls[1]
      and impl["attempts"] == 2, len(calls))
check("tdd-fix: task done with visible acceptance passing", t["status"] == "done" and t["steps"][3]["result"]["all_passed"],
      t.get("error"))
check("tdd-fix: command success alone leaves independent claims unverified", t["result"]["verified"] is False)
patch = (paths.TASKS / t["id"] / "deliverables" / "changes.patch").read_text(encoding="utf-8")
check("deliver writes a patch excluding .hermeslab", "x * 2" in patch and ".hermeslab" not in patch, patch[:300])
check("source folder untouched", "x + x + 1" in (src / "pkg" / "calc.py").read_text(encoding="utf-8"))
rc = cli.main(["task", "apply", t["id"]])
check("apply without --yes changes nothing", rc == 0 and "x + x + 1" in (src / "pkg" / "calc.py").read_text(encoding="utf-8"))
rc = cli.main(["task", "apply", t["id"], "--yes"])
check("apply --yes writes the change", rc == 0 and "x * 2" in (src / "pkg" / "calc.py").read_text(encoding="utf-8"))

# failure handling: agent keeps failing -> bounded attempts -> needs-review (not a crash)
(src / "pkg" / "calc.py").write_text("def double(x):\n    return x + x + 1\n", encoding="utf-8")
calls.clear()
hermes_mod.run_agent = lambda *a, **k: (calls.append(1), {"returncode": 0, "timed_out": False, "cancelled": False,
                                                          "seconds": 0.1, "tool_calls": [], "tool_results": 0,
                                                          "final": "no change"})[-1]
steps = workflows.build("tdd-fix", "Fix double", accept, True, self_check=False)
t = tasks.create("Fix double", "tdd-fix", steps, mode="autonomous", source=str(src), acceptance=accept)
t = runner.run(t["id"], echo=quiet)
check("persistent failure ends in needs-review after bounded attempts", t["status"] == "needs-review" and len(calls) == 2,
      (t["status"], len(calls)))

# generation failure escalates the specialist to Qwen
FAKE["model"] = "gemma-e4b"
steps = workflows.build("doc", "Doc", [], True)
t = tasks.create("Doc", "doc", steps, source=str(src))
REPLIES[:] = ["", "# Doc\n" + "Useful text. " * 30]
t = runner.run(t["id"], echo=quiet)
gen = t["steps"][1]
check("short specialist output escalates to Qwen", t["status"] == "done" and gen.get("model_override") == "qwen-flash-next"
      and gen["model"] == "qwen-flash-next", gen)

# cancellation and recovery
steps = workflows.build("doc", "Doc", [], True)
t = tasks.create("Doc", "doc", steps, source=str(src))
tasks.request_cancel(t["id"])
t = runner.run(t["id"], echo=quiet)
check("cancel before run -> cancelled", t["status"] == "cancelled")
steps = workflows.build("doc", "Doc", [], True)
t = tasks.create("Doc", "doc", steps, source=str(src))
t["status"] = "running"
t["runner"] = {"pid": 999999, "create_time": 1.0, "name": "python.exe"}
t["steps"][0]["status"] = "running"
tasks.save(t)
changed = tasks.recover_all()
t2 = tasks.load(t["id"])
check("recover marks dead-runner tasks interrupted and resumable", t["id"] in changed and t2["status"] == "interrupted"
      and t2["steps"][0]["status"] == "pending")
REPLIES[:] = ["# Doc\n" + "Resumed text. " * 30]
t3 = runner.run(t["id"], echo=quiet)
check("interrupted task resumes to done", t3["status"] == "done")

# requirement self-check: visible test passes with a partial fix; the self-check catches and fixes the rest
(src / "pkg" / "calc.py").write_text("def double(x):\n    return x + x + 1\n", encoding="utf-8")
SPEC_OK = ("import os, sys; sys.path.insert(0, os.getcwd())\nfrom pkg.calc import double\nok = 0\n"
           "for n, (a, want) in enumerate([(3, 6), (-2, -4)], 1):\n"
           "    try:\n        good = double(a) == want\n    except Exception as e:\n        good = False\n"
           "    print(f'REQ {n} PASS' if good else f'REQ {n} FAIL: double({a})')\n    ok += good\n"
           "print(f'{ok}/2 requirements passed')\nsys.exit(0 if ok == 2 else 1)\n")
sc_calls, sc_plan = [], {}


def sc_agent(prompt, sess, workspace, step_dir, max_turns=14, toolsets=("terminal",), timeout=2400, cancelled=None):
    ws = Path(workspace)
    if "Independent requirements check" not in prompt:  # implement: partial fix, passes the visible test only
        (ws / "pkg" / "calc.py").write_text("def double(x):\n    return x * 2 if x >= 0 else 0\n", encoding="utf-8")
        return {"returncode": 0, "timed_out": False, "cancelled": False, "seconds": 0.1, "tool_calls": [{}],
                "tool_results": 1, "final": "partial"}
    sc_calls.append(prompt)
    n = len(sc_calls)
    (ws / ".hermeslab").mkdir(exist_ok=True)
    if sc_plan.get("write", True):
        (ws / ".hermeslab" / "requirements.md").write_text("1. double(3) == 6\n2. double(-2) == -4\n", encoding="utf-8")
        script = SPEC_OK if sc_plan.get("count", True) else "print('checked')\n"
        (ws / ".hermeslab" / "spec_check.py").write_text(script, encoding="utf-8")
    if n >= sc_plan.get("fix_on", 1):
        (ws / "pkg" / "calc.py").write_text("def double(x):\n    return x * 2\n", encoding="utf-8")
    return {"returncode": sc_plan.get("rc", 0), "timed_out": False, "cancelled": False, "seconds": 0.1,
            "tool_calls": [{}], "tool_results": 1, "final": "checked 2 requirements"}


def sc_task(**plan):
    sc_calls.clear()
    sc_plan.clear()
    sc_plan.update(plan)
    steps = workflows.build("multi-file", "Make double correct for all ints", accept, True, self_check=True)
    t = tasks.create("Make double correct for all ints", "multi-file", steps, mode="autonomous", source=str(src),
                     acceptance=accept)
    return runner.run(t["id"], echo=quiet)


hermes_mod.run_agent = sc_agent
t = sc_task()
ids = [s["id"] for s in t["steps"]]
check("self-check steps follow verify in code workflows", ids == ["inspect", "implement", "verify", "selfcheck", "recheck",
                                                                  "deliver"], ids)
check("self-check is opt-in and never added to report workflows",
      "selfcheck" not in [s["id"] for s in workflows.build("multi-file", "x", accept, True)]
      and "selfcheck" not in [s["id"] for s in workflows.build("doc", "x", [], True, self_check=True)]
)
d = paths.TASKS / t["id"]
summary = (d / "deliverables" / "summary.md").read_text(encoding="utf-8")
check("self-check catches a spec gap the visible test missed", t["status"] == "done" and "x * 2\n" in
      (Path(t["workspace"]) / "pkg" / "calc.py").read_text(encoding="utf-8"), t.get("error"))
rc = next(s for s in t["steps"] if s["id"] == "recheck")
check("recheck runs acceptance plus requirement checks and records counts",
      rc["result"]["requirements"] == {"passed": 2, "total": 2} and len(rc["result"]["commands"]) == 2, rc["result"])
check("pre-self-check state kept and self-check changes reported",
      "x >= 0" in (d / "pre-selfcheck" / "pkg" / "calc.py").read_text(encoding="utf-8")
      and "2/2 written requirements" in summary and "pkg/calc.py" in summary
      and "x * 2" in (d / "deliverables" / "selfcheck-changes.patch").read_text(encoding="utf-8")
      and (d / "deliverables" / "spec_check.py").exists(), summary)
check("self-check prompt asks for quoted requirements and executable checks",
      "requirements.md" in sc_calls[0] and "spec_check.py" in sc_calls[0] and "never weaken" in sc_calls[0])
check("final patch excludes the check files", ".hermeslab" not in (d / "deliverables" / "changes.patch").read_text(encoding="utf-8"))

def kept_pre(t):
    return "x >= 0" in (Path(t["workspace"]) / "pkg" / "calc.py").read_text(encoding="utf-8")


t = sc_task(fix_on=9)
summary = (paths.TASKS / t["id"] / "deliverables" / "summary.md").read_text(encoding="utf-8")
check("failing requirement checks: one attempt, pre-check code kept, warning reported, task done",
      t["status"] == "done" and len(sc_calls) == 1 and kept_pre(t) and t["result"]["warnings"]
      and "REQ 2 FAIL" in summary and "WARNING" in summary, (t["status"], len(sc_calls), t.get("warnings")))
check("pre-check fallback keeps the self-check evidence files",
      (Path(t["workspace"]) / ".hermeslab" / "spec_check.py").exists())

t = sc_task(count=False)
check("a check script that reports no count does not pass (warning, pre-check code kept)",
      t["status"] == "done" and kept_pre(t) and "did not report" in " ".join(t["result"]["warnings"]), t.get("warnings"))

t = sc_task(write=False)
check("self-check without its files: warning, pre-check code kept", t["status"] == "done" and kept_pre(t)
      and t["result"]["warnings"], t.get("warnings"))


def breaking_agent(prompt, sess, workspace, step_dir, **kw):
    out = sc_agent(prompt, sess, workspace, step_dir, **kw)
    if "Independent requirements check" in prompt:
        (Path(workspace) / "pkg" / "calc.py").write_text("def double(x):\n    return 0\n", encoding="utf-8")
    return out


hermes_mod.run_agent = breaking_agent
t = sc_task()
check("a self-check that breaks the acceptance tests is discarded", t["status"] == "done" and kept_pre(t)
      and t["result"]["warnings"], t.get("warnings"))
hermes_mod.run_agent = sc_agent

t = sc_task(rc=1)
check("self-check that used its whole turn budget is still judged by the re-run", t["status"] == "done"
      and not t["result"]["warnings"] and not kept_pre(t), t.get("warnings"))

# retrieval
hits =context.retrieve(src, "interval coverage demo")
check("retrieval finds the README passage", hits and hits[0]["path"] == "README.md", hits[:1])

# leftover Hermes gateway: a grandchild that outlives the one-shot chat is ended at the step's end
GRANDCHILD = ("import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(90)'], "
              "creationflags=subprocess.DETACHED_PROCESS); time.sleep(2)")
real_env = hermes_mod.profile_env
hermes_mod.profile_env = lambda profile, *a, **k: (profile.mkdir(parents=True, exist_ok=True),
                                                  ([sys.executable, "-c", GRANDCHILD, "x"], dict(os.environ)))[1]
out = REAL_RUN_AGENT("p", {"port": 1}, Path(TMP), Path(TMP) / "gw-step", timeout=60)
hermes_mod.profile_env = real_env
lc = out.get("leftover_cleanup") or {}
check("a leftover gateway-like grandchild is terminated after a normal exit",
      out["returncode"] == 0 and len(lc.get("terminated", [])) == 1 and not lc.get("refused"), out)

server.shutdown()
print("\nALL PASSED" if not failures else f"\n{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
