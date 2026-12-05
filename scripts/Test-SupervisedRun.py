"""Regression tests for the PR #1 review findings on the supervised experiment scripts.

Offline and portable: no engine, no model file, no inference, temporary state. Covers:
  F1 a supervisor abort is fatal (not swallowed by probe handlers; no new work after it)
  F2 cancellation and process-tree cleanup (grandchildren included) before the lease would be released
  F3 RAM admission cannot be bypassed by an explicit budget and is re-checked per arm
  F4 status and exit codes separate success, model-negative, refused, failed/partial and aborted
  F5 receipts carry prompt hashes and arm order
  F6 model identity is checked against the pinned record and receipt
"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

TMP = Path(tempfile.mkdtemp(prefix="supervised-run-test-"))
os.environ["HERMESLAB_STATE"] = str(TMP / "state")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import psutil  # noqa: E402

import resource_supervisor as rs  # noqa: E402
import supervised_run as sr  # noqa: E402
from hermeslab import paths  # noqa: E402

assert str(paths.STATE).startswith(str(TMP)), "tests must use temporary state"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


canary = load("qwen36_canary", "Invoke-Qwen36Canary.py")
prefill = load("qwen36_prefill", "Measure-Qwen36Prefill.py")
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


# --------------------------------------------------------------------------- fakes

class FakeSampler:
    def __init__(self):
        self.reads = 0

    def sample(self):
        self.reads += 2**20
        return {"time": time.monotonic(), "available_gib": 20.0, "disk_write_bytes": 0, "disk_read_bytes": self.reads}


def evaluator(abort_after_s=None):
    """ok until abort_after_s seconds after creation, then abort."""
    t0 = time.monotonic()

    def evaluate(sample, state, policy):
        if abort_after_s is not None and time.monotonic() - t0 >= abort_after_s:
            return rs.Decision("abort", ["test: available RAM below floor"])
        return rs.Decision("ok", [])
    return evaluate


def supervision(abort_after_s=None, join_timeout_s=10.0):
    return sr.Supervision(rs.Policy(), FakeSampler(), None, evaluator(abort_after_s), interval_s=0.0,
                          join_timeout_s=join_timeout_s)


def raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    except BaseException:  # noqa: BLE001
        return False
    return False


# --------------------------------------------------------------------------- F1 abort is fatal

check("F1 SupervisorAbort is not an Exception subclass", not issubclass(sr.SupervisorAbort, Exception))

sup = supervision(abort_after_s=0.3)
calls = []


def slow(cancel):
    calls.append(1)
    cancel.wait(5)
    return "late"


check("F1 abort during a supervised call raises SupervisorAbort", raises(lambda: sup.run("x", slow), sr.SupervisorAbort))
check("F1 worker saw the cancellation", sup.cancel.is_set())
check("F1 abort is latched: check() raises afterwards", raises(sup.check, sr.SupervisorAbort))
n = len(calls)
check("F1 no new supervised work starts after an abort",
      raises(lambda: sup.run("y", slow), sr.SupervisorAbort) and len(calls) == n)

# Canary probes: their `except Exception` must not swallow the abort, and the second variant must never run.
posts = []


def fake_post_slow(port, body):
    posts.append(body)
    time.sleep(1.5)
    return {"choices": [{"message": {"content": "x"}}]}, 1.5


sup = supervision(abort_after_s=0.3)
rec = {"probes": {}}
check("F1 canary tool variants: abort propagates through the probe handler",
      raises(lambda: canary.run_tool_variants(sup, 1, "m", rec, post_fn=fake_post_slow), sr.SupervisorAbort))
check("F1 canary tool variants: no second variant after abort", len(posts) == 1, f"posts={len(posts)}")

# --------------------------------------------------------------------------- F4 outcomes and statuses


def fake_post(reply):
    def post(port, body):
        if isinstance(reply, Exception):
            raise reply
        return reply(body), 0.01
    return post


def tool_reply(body):
    if any(m.get("role") == "tool" for m in body["messages"]):
        return {"choices": [{"message": {"content": "The result is 6,912."}}]}
    return {"choices": [{"message": {"content": "", "tool_calls": [
        {"id": "c1", "function": {"name": "add", "arguments": json.dumps({"a": 1234, "b": 5678})}}]},
        "finish_reason": "tool_calls"}]}


sup = supervision()
r_pass = canary.tool_probe(sup, "t", 1, "m", {}, fake_post(tool_reply))
r_neg = canary.tool_probe(sup, "t", 1, "m", {}, fake_post(lambda b: {"choices": [{"message": {"content": "6912"}}]}))
r_err = canary.tool_probe(sup, "t", 1, "m", {}, fake_post(ConnectionError("refused")))
check("F4 correct tool call -> pass", r_pass["outcome"] == "pass", str(r_pass))
check("F4 skipped tool call -> model_negative (a result)", r_neg["outcome"] == "model_negative")
check("F4 transport failure -> error (operational), not model_negative", r_err["outcome"] == "error")
chat_err = canary.chat_probe(sup, 1, "m", fake_post(TimeoutError("timed out")))
check("F4 chat probe timeout -> error", chat_err["outcome"] == "error")
check("F5 probes record a prompt sha256", len(r_pass.get("prompt_sha256", "")) == 64)
check("F5 prompt hash is stable and content-sensitive",
      sr.body_hash({"messages": [{"role": "user", "content": "a"}]}) == sr.body_hash({"messages": [{"role": "user", "content": "a"}], "max_tokens": 9})
      and sr.body_hash({"messages": [{"role": "user", "content": "a"}]}) != sr.body_hash({"messages": [{"role": "user", "content": "b"}]}))

cases = [(["pass", "pass"], {}, "completed", 0), (["pass", "model_negative"], {}, "completed_model_negative", 1),
         (["pass", "error"], {}, "partial", 3), (["error"], {}, "failed", 3), ([], {}, "failed", 3),
         (["pass"], {"fatal_error": RuntimeError()}, "partial", 3), ([], {"fatal_error": RuntimeError()}, "failed", 3),
         (["pass"], {"aborted": True}, "aborted", 4), ([], {"refused": "x"}, "refused", 2)]
for outs, kw, want, code in cases:
    got = sr.run_status(outs, **kw)
    check(f"F4 status {outs} {list(kw)} -> {want}/{code}", got == want and sr.exit_code(got) == code, got)
check("F4 unclean cleanup turns a completed run into a failure exit", sr.exit_code("completed", cleanup_ok=False) == 3)
check("F4 unclean cleanup keeps an abort an abort", sr.exit_code("aborted", cleanup_ok=False) == 4)

# --------------------------------------------------------------------------- F2 cancellation and tree cleanup

PIDFILE = TMP / "grandchild.pid"
SPAWN = (
    "import subprocess, sys, time\n"
    "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], creationflags=0x00000008)\n"  # DETACHED
    f"open(r'{PIDFILE}', 'w').write(str(g.pid))\n"
    "time.sleep(float(sys.argv[1]))\n"
)


def grandchild():
    """(pid, started_before) of the fixture's grandchild, from its pid file; None if it never started."""
    for _ in range(100):
        if PIDFILE.exists() and PIDFILE.read_text().strip():
            return int(PIDFILE.read_text())
        time.sleep(0.1)
    return None


def gone(pid, since):
    """True if no process with this pid created at or after `since` is still running (PID reuse safe)."""
    if pid is None:
        return False
    try:
        proc = psutil.Process(pid)
        return proc.create_time() < since - 1 or proc.status() == psutil.STATUS_ZOMBIE
    except psutil.Error:
        return True


# (a) supervisor abort while a process tree runs: tree must be gone once close() returns
PIDFILE.unlink(missing_ok=True)
since = time.time()
sup = supervision(abort_after_s=2.0)
with open(TMP / "a.log", "w") as lg:
    aborted = raises(lambda: sup.run("tree", lambda cancel: sup.run_tree([sys.executable, "-c", SPAWN, "120"], lg, 60)),
                     sr.SupervisorAbort)
g = grandchild()
report = sup.close()
check("F2 abort during a process tree raises", aborted)
check("F2 grandchild started (fixture sanity)", g is not None)
check("F2 after close(): no owned process alive (lease may be released)", sup.cleanup_ok, str(report))
check("F2 detached grandchild terminated", gone(g, since))

# (b) timeout where the root exits early and leaves a detached grandchild: the job must still end it
PIDFILE.unlink(missing_ok=True)
since = time.time()
sup = supervision()
with open(TMP / "b.log", "w") as lg:
    res = sup.run("tree2", lambda cancel: sup.run_tree([sys.executable, "-c", SPAWN, "0"], lg, 30))
g = grandchild()
time.sleep(0.5)
check("F2 root exited normally", res["returncode"] == 0 and not res["timed_out"], str(res))
check("F2 grandchild started (fixture sanity, b)", g is not None)
check("F2 orphaned detached grandchild contained by the job and ended", gone(g, since))
sup.close()

# (c) explicit cancellation (no abort): the worker stops promptly and the tree is cleaned
PIDFILE.unlink(missing_ok=True)
since = time.time()
sup = supervision()
import threading  # noqa: E402
threading.Timer(1.5, sup.cancel.set).start()
t0 = time.monotonic()
with open(TMP / "c.log", "w") as lg:
    res = sup.run("tree3", lambda cancel: sup.run_tree([sys.executable, "-c", SPAWN, "120"], lg, 60))
g = grandchild()
check("F2 cancellation stops the tree within seconds", res["cancelled"] and time.monotonic() - t0 < 20, str(res))
time.sleep(0.5)
check("F2 cancelled tree's grandchild ended", gone(g, since))
sup.close()
check("F2 close() after cancellation reports clean", sup.cleanup_ok)

# --------------------------------------------------------------------------- F3 admission

adm = sr.admit_host_budget(12.0, None, 3.5, 4.5, 8192)
check("F3 default budget = available - reserve - overhead", adm["selected_mib"] == 4096, str(adm))
adm = sr.admit_host_budget(12.0, 6000, 3.5, 4.5, 8192)
check("F3 explicit budget above the RAM limit is refused", adm["selected_mib"] is None, str(adm))
adm = sr.admit_host_budget(30.0, 9000, 3.5, 4.5, 8192)
check("F3 explicit budget above the cap is refused", adm["selected_mib"] is None)
adm = sr.admit_host_budget(30.0, 2000, 3.5, 4.5, 8192)
check("F3 explicit budget inside the limit is kept exactly", adm["selected_mib"] == 2000)
check("F3 budget below the floor is refused", sr.admit_host_budget(8.5, None, 3.5, 4.5, 8192)["selected_mib"] is None)

# canary preflight refuses an explicit budget that does not fit
saved = (canary.sr.verify_model, canary.engines_running, canary.port_free)
canary.sr.verify_model = lambda *a, **k: {"ok": True, "reason": "test"}
canary.engines_running = lambda: []
canary.port_free = lambda port: True
args = SimpleNamespace(full_hash=False, port=1, host_budget_mib=7000)
r = {}
why = canary.preflight(args, r, avail_fn=lambda: 10.0)
check("F3 canary preflight refuses an explicit budget above the RAM limit", why and "RAM admission" in why, str(why))
args.host_budget_mib = None
check("F3 canary preflight admits the computed budget", canary.preflight(args, {}, avail_fn=lambda: 16.0) is None)
canary.sr.verify_model, canary.engines_running, canary.port_free = saved


# prefill arms: per-arm re-admission, failure stops the run, abort stops further launches
class FakeEngine:
    made = []

    def __init__(self, fail_start=False):
        self.fail_start, self.stopped = fail_start, False
        FakeEngine.made.append(self)

    def start(self, tick=None, timeout=0):
        if tick:
            tick("launch")
        if self.fail_start:
            raise RuntimeError("launch failed")
        return "m"

    def stop(self):
        self.stopped = True
        return {"engines_after": []}


def ok_request(body):
    return {"timings": {"prompt_n": 5000, "prompt_ms": 1000.0}, "choices": [{"message": {"content": "ok"}}]}, 0.01


arms = prefill.plan_arms("ABA", 9000, 1582)
check("F5 plan ABA = large, small, large", [x[1] for x in arms] == ["large", "small", "large"], str(arms))
check("F5 invalid order is rejected", raises(lambda: prefill.plan_arms("AXB", 1, 1), ValueError))

FakeEngine.made = []
rec = {"arms": []}
st = prefill.run_arms(arms, rec, supervision(), lambda arm, b: FakeEngine(), ok_request, lambda: 0, lambda: 30.0)
check("F4 prefill all arms done -> completed", st == ["done"] * 3 and prefill.arms_status(rec, 3) == "completed", str(st))
check("F5 prefill requests record prompt hashes",
      all(len(q["prompt_sha256"]) == 64 for x in rec["arms"] for q in x["requests"]))
check("F5 the two prompts differ (reversed file order)",
      rec["arms"][0]["requests"][0]["prompt_sha256"] != rec["arms"][0]["requests"][1]["prompt_sha256"])

FakeEngine.made = []
rec = {"arms": []}


def failing_request(body):
    raise TimeoutError("read timed out")


st = prefill.run_arms(arms, rec, supervision(), lambda arm, b: FakeEngine(), failing_request, lambda: 0, lambda: 30.0)
check("F4 prefill request error -> arm failed (not done)", st == ["failed"], str(st))
check("F4 prefill stops after a failed arm (no further launches)", len(FakeEngine.made) == 1)
check("F4 prefill failed run status/exit", prefill.arms_status(rec, 3) == "failed" and sr.exit_code("failed") == 3)
check("F2 prefill failed arm's engine was stopped", FakeEngine.made[0].stopped)

FakeEngine.made = []
rec = {"arms": []}
st = prefill.run_arms(arms, rec, supervision(), lambda arm, b: FakeEngine(), ok_request, lambda: 0,
                       lambda: 30.0 if len(FakeEngine.made) < 1 else 6.0)
check("F3 prefill re-admits each arm: arm refused when RAM dropped", st[-1].startswith("refused"), str(st))
check("F4 prefill partial when a later arm is refused", prefill.arms_status(rec, 3) == "partial")

FakeEngine.made = []
rec = {"arms": []}


def slow_request(body):
    time.sleep(1.0)
    return ok_request(body)


sup = supervision(abort_after_s=0.5)
check("F1 prefill abort propagates out of the arm loop",
      raises(lambda: prefill.run_arms(arms, rec, sup, lambda arm, b: FakeEngine(), slow_request, lambda: 0,
                                      lambda: 30.0), sr.SupervisorAbort))
check("F1 prefill launches no arm after the abort", len(FakeEngine.made) == 1, f"made={len(FakeEngine.made)}")
check("F2 prefill aborted arm's engine was stopped", FakeEngine.made[0].stopped)
check("F4 prefill aborted status", prefill.arms_status(rec, 3, aborted=True) == "aborted")

# --------------------------------------------------------------------------- F6 model identity

mdir = TMP / "model"
mdir.mkdir()
f = mdir / "m.gguf"
f.write_bytes(b"x" * 4096)
digest = hashlib.sha256(f.read_bytes()).hexdigest()
meta = mdir / "meta.json"
meta.write_text(json.dumps({"repo": "r/m", "revision": "abc", "files": [
    {"rfilename": "m.gguf", "size": 4096, "lfs": {"sha256": digest}}]}))
receipt = mdir / "m.gguf.download.json"


def write_receipt(**over):
    base = {"repo": "r/m", "revision": "abc", "size": 4096, "sha256_expected": digest, "sha256_actual": digest,
            "status": "verified", "finished": "2999-01-01T00:00:00+00:00"}
    base.update(over)
    receipt.write_text(json.dumps(base))


write_receipt()
check("F6 matching pin and receipt -> ok", sr.verify_model(f, meta)["ok"])
check("F6 full hash matches pin", sr.verify_model(f, meta, full_hash=True)["ok"])
write_receipt(status="running")
check("F6 unverified receipt -> refused", not sr.verify_model(f, meta)["ok"])
write_receipt(sha256_actual="0" * 64)
check("F6 receipt hash differs from pin -> refused", not sr.verify_model(f, meta)["ok"])
write_receipt(revision="other")
check("F6 receipt from another revision -> refused", not sr.verify_model(f, meta)["ok"])
write_receipt(finished="2000-01-01T00:00:00+00:00")
check("F6 file modified after its receipt -> refused", not sr.verify_model(f, meta)["ok"])
write_receipt()
f.write_bytes(b"y" * 4096)
check("F6 same size, different content -> full hash refuses", not sr.verify_model(f, meta, full_hash=True)["ok"])
f.write_bytes(b"x" * 4095)
check("F6 size mismatch -> refused", not sr.verify_model(f, meta)["ok"])
check("F6 missing receipt -> refused", not sr.verify_model(f, meta, mdir / "none.json")["ok"])

print("ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
