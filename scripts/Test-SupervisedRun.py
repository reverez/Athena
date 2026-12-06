"""Regression tests for the PR #1 review findings on the supervised experiment scripts.

Offline and portable: no engine, no model file, no inference, temporary state. Covers:
  F1 a supervisor abort is fatal (not swallowed by probe handlers; no new work after it)
  F2 cancellation and process-tree cleanup (grandchildren included) before the lease would be released
  F3 RAM admission cannot be bypassed by an explicit budget and is re-checked per arm
  F4 status and exit codes separate success, model-negative, refused, failed/partial and aborted
  F5 receipts carry prompt hashes and arm order
  F6 model identity is checked against the pinned record and receipt
Second review (R1-R5):
  R1 durable recovery barrier: survives its writer's exit, blocks lease.acquire(), cleared only after inspection
  R2 cleanup exceptions / missing stop evidence are failures, never clean
  R3 harness and Hermes exit codes are judged together with their result files
  R4 process-owning workers vs HTTP-only workers; no launch after close
  R5 a surviving (real) engine process makes cleanup unclean; end-to-end both scripts write the barrier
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


def fake_cleanup(engine):
    """stop_and_verify_engine with a quiet machine: no engines running, port free."""
    return sr.stop_and_verify_engine(engine, 1, engines_fn=lambda: [], port_free_fn=lambda p: True, wait_s=0)


def ok_request(body):
    return {"timings": {"prompt_n": 5000, "prompt_ms": 1000.0}, "choices": [{"message": {"content": "ok"}}]}, 0.01


arms = prefill.plan_arms("ABA", 9000, 1582)
check("F5 plan ABA = large, small, large", [x[1] for x in arms] == ["large", "small", "large"], str(arms))
check("F5 invalid order is rejected", raises(lambda: prefill.plan_arms("AXB", 1, 1), ValueError))

FakeEngine.made = []
rec = {"arms": []}
st = prefill.run_arms(arms, rec, supervision(), lambda arm, b: FakeEngine(), ok_request, lambda: 0, lambda: 30.0,
                      cleanup_fn=fake_cleanup)
check("F4 prefill all arms done -> completed", st == ["done"] * 3 and prefill.arms_status(rec, 3) == "completed", str(st))
check("F5 prefill requests record prompt hashes",
      all(len(q["prompt_sha256"]) == 64 for x in rec["arms"] for q in x["requests"]))
check("F5 the two prompts differ (reversed file order)",
      rec["arms"][0]["requests"][0]["prompt_sha256"] != rec["arms"][0]["requests"][1]["prompt_sha256"])

FakeEngine.made = []
rec = {"arms": []}


def failing_request(body):
    raise TimeoutError("read timed out")


st = prefill.run_arms(arms, rec, supervision(), lambda arm, b: FakeEngine(), failing_request, lambda: 0, lambda: 30.0,
                      cleanup_fn=fake_cleanup)
check("F4 prefill request error -> arm failed (not done)", st == ["failed"], str(st))
check("F4 prefill stops after a failed arm (no further launches)", len(FakeEngine.made) == 1)
check("F4 prefill failed run status/exit", prefill.arms_status(rec, 3) == "failed" and sr.exit_code("failed") == 3)
check("F2 prefill failed arm's engine was stopped", FakeEngine.made[0].stopped)

FakeEngine.made = []
rec = {"arms": []}
st = prefill.run_arms(arms, rec, supervision(), lambda arm, b: FakeEngine(), ok_request, lambda: 0,
                       lambda: 30.0 if len(FakeEngine.made) < 1 else 6.0, cleanup_fn=fake_cleanup)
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
                                      lambda: 30.0, cleanup_fn=fake_cleanup), sr.SupervisorAbort))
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

# =========================================================================== second review (R1-R5)
from hermeslab import lease, ownership  # noqa: E402

# --------------------------------------------------------------------------- R1 durable recovery barrier
rdir = TMP / "r1-state"
rdir.mkdir()
lp = rdir / "lease.json"
dead = {"pid": 999999, "create_time": 1.0, "name": "gone.exe"}   # an owner that no longer exists
lp.write_text(json.dumps({"purpose": "crashed run", "owner": dead, "acquired": "x"}))
lease.require_recovery("cleanup not proven: test", run="exp-x", processes=[dead], path=lp)
check("R1 barrier file written next to the lease", lease.recovery_path(lp).exists())
try:
    lease.acquire("next", path=lp)
    got = None
except lease.RecoveryRequired as e:
    got = e
check("R1 acquire refuses after the writer exited (stale lease does not unlock)", got is not None)
check("R1 RecoveryRequired is a LeaseBusy (existing callers such as the daemon refuse)",
      isinstance(got, lease.LeaseBusy))
check("R1 clear_stale removes the stale lease but never the barrier",
      lease.clear_stale(path=lp, engines_fn=lambda: [], port_free_fn=lambda p: True) is not None
      and lease.recovery_required(lp) is not None)
check("R1 acquire still refuses with no lease file at all", raises(lambda: lease.acquire("next", path=lp),
                                                                     lease.RecoveryRequired))
lease.recovery_path(lp).write_text("{not json")
check("R1 an unreadable barrier still blocks (fail closed)", raises(lambda: lease.acquire("next", path=lp),
                                                                      lease.RecoveryRequired))
lease.recovery_path(lp).unlink()
lease.require_recovery("cleanup not proven: test", run="exp-x", processes=[dead], path=lp)
check("R1 clear refuses while a recorded process is alive",
      raises(lambda: lease.clear_recovery(lp, alive_fn=lambda r: True, engines_fn=lambda: []), RuntimeError)
      and lease.recovery_required(lp) is not None)
check("R1 clear refuses while any engine runs",
      raises(lambda: lease.clear_recovery(lp, alive_fn=lambda r: False,
                                          engines_fn=lambda: [{"pid": 1, "name": "inferssd-server.exe"}]),
             RuntimeError) and lease.recovery_required(lp) is not None)
cleared = lease.clear_recovery(lp, alive_fn=lambda r: False, engines_fn=lambda: [], port_free_fn=lambda p: True)
check("R1 clear after inspection removes the barrier and keeps a record",
      cleared and lease.recovery_required(lp) is None and list(rdir.glob("recovery-cleared-*.json")))
check("R1 acquire works again after clearing", lease.acquire("next", path=lp)["purpose"] == "next")
lease.release(path=lp)

rec = {}
me = ownership.me()
lease.acquire("run", owner=me, path=lp)
ok = sr.settle_lease({"ok": True, "problems": []}, me, rec, "exp-ok", path=lp)
check("R1 clean verdict releases the lease, no barrier", ok and not lp.exists() and lease.recovery_required(lp) is None)
lease.acquire("run", owner=me, path=lp)
rec = {}
ok = sr.settle_lease({"ok": False, "problems": ["engine 0: engine.stop() raised"]}, me, rec, "exp-bad", path=lp)
check("R1 unclean verdict keeps the lease and writes the barrier",
      not ok and lp.exists() and rec["lease_released"] is False and lease.recovery_required(lp) is not None)
lease.release(me, path=lp)
check("R1 barrier still blocks after the lease is gone", raises(lambda: lease.acquire("x", path=lp),
                                                                lease.RecoveryRequired))
lease.clear_recovery(lp, alive_fn=lambda r: False, engines_fn=lambda: [], port_free_fn=lambda p: True)

# A failed verdict is guarded before collecting telemetry. A clean verdict must have a written receipt.
lease.acquire("run", owner=me, path=lp)
rec = {"status": "completed"}
observed = []


def unavailable_summary():
    observed.append(bool(lease.recovery_required(lp)))
    raise OSError("telemetry unavailable")


code = sr.finish_run({"ok": False, "problems": ["cleanup failed"]}, me, rec, rdir, lambda: None,
                     enrich=unavailable_summary, path=lp)
check("R1 dirty cleanup writes the barrier before failing telemetry",
      code == 3 and observed == [True] and not rec["lease_released"] and "telemetry" in rec["telemetry_error"])
lease.release(me, path=lp)
lease.clear_recovery(lp, alive_fn=lambda r: False, engines_fn=lambda: [], port_free_fn=lambda p: True)
lease.acquire("run", owner=me, path=lp)
rec = {"status": "completed"}


def receipt_unwritable():
    raise OSError("receipt denied")


code = sr.finish_run({"ok": True, "problems": []}, me, rec, rdir, receipt_unwritable, path=lp)
check("R1 clean teardown with an unwritable receipt retains lease and barrier",
      code == 3 and lp.exists() and lease.recovery_required(lp) is not None)
lease.release(me, path=lp)
lease.clear_recovery(lp, alive_fn=lambda r: False, engines_fn=lambda: [], port_free_fn=lambda p: True)


# --------------------------------------------------------------------------- R2 cleanup exceptions and evidence


class StopEngine:
    def __init__(self, stop=lambda: {"engines_after": []}, owned=None, port=1):
        self._stop, self.owned, self.port = stop, owned or {}, port

    def start(self, tick=None, timeout=0):
        return "m"

    def stop(self):
        return self._stop()


def boom():
    raise OSError("stop command failed")


quiet = dict(engines_fn=lambda: [], port_free_fn=lambda p: True, wait_s=0)
c = sr.stop_and_verify_engine(StopEngine(boom), 1, **quiet)
check("R2 engine.stop() exception -> cleanup not ok (even on a quiet machine)",
      c["ok"] is False and "raised" in "; ".join(c["problems"]), str(c))
c = sr.stop_and_verify_engine(StopEngine(lambda: None), 1, **quiet)
check("R2 missing stop report -> not ok", c["ok"] is False)
c = sr.stop_and_verify_engine(StopEngine(), 1, engines_fn=lambda: [{"pid": 7, "name": "inferssd-server.exe"}],
                              port_free_fn=lambda p: True, wait_s=0)
check("R2 engine still running after stop -> not ok", c["ok"] is False)
c = sr.stop_and_verify_engine(StopEngine(), 1, engines_fn=lambda: [], port_free_fn=lambda p: False, wait_s=0)
check("R2 port not released -> not ok", c["ok"] is False)
c = sr.stop_and_verify_engine(StopEngine(), 1, **quiet)
check("R2 clean stop with evidence -> ok", c["ok"] is True, str(c))
check("R2 verdict: launched engine without a cleanup record -> unclean", not sr.cleanup_verdict(None, [None])["ok"])
s_unclosed = supervision()
check("R2 verdict: supervision never closed -> unclean", not sr.cleanup_verdict(s_unclosed, [])["ok"])
s_unclosed.close()


def raising_cleanup(engine):
    return sr.stop_and_verify_engine(StopEngine(boom), 1, **quiet)


FakeEngine.made = []
rec = {"arms": []}
st = prefill.run_arms(arms, rec, supervision(), lambda arm, b: FakeEngine(), ok_request, lambda: 0, lambda: 30.0,
                      cleanup_fn=raising_cleanup)
check("R2 prefill: arm whose engine cleanup is not proven -> failed, run stops",
      st == ["failed"] and len(FakeEngine.made) == 1 and not rec["arms"][0]["engine_cleanup"]["ok"], str(st))

# --------------------------------------------------------------------------- R3 exit codes with results
cases = [({"returncode": 0}, True, (1,), "pass"), ({"returncode": 3}, True, (1,), "error"),
         ({"returncode": 1}, True, (1,), "error"), ({"returncode": 1}, False, (1,), "model_negative"),
         ({"returncode": 3}, False, (1,), "error"), ({"returncode": 0}, None, (1,), "error"),
         ({"returncode": 0, "timed_out": True}, True, (1,), "error"), ({"returncode": None}, True, (1,), "error"),
         ({"returncode": 0}, False, (0,), "model_negative"), ({"returncode": 2}, False, (0,), "error")]
for run, passed, codes, want in cases:
    check(f"R3 tree_outcome rc={run.get('returncode')} passed={passed} codes={codes} -> {want}",
          sr.tree_outcome(run, passed, codes) == want)

# end to end: a real harness process that writes a passing result.json and then crashes (exit 3)
fake_root = TMP / "fake-root"
(fake_root / "scripts").mkdir(parents=True)
(fake_root / "scripts" / "Test-HermesMultiFileTask.py").write_text(
    "import json, sys\n"
    "out = sys.argv[sys.argv.index('--output') + 1]\n"
    "code = int(open(out + '/../exit.txt').read())\n"
    "json.dump({'passed': True}, open(out + '/result.json', 'w'))\n"
    "sys.exit(code)\n")
saved_root = canary.ROOT
canary.ROOT = fake_root
out_dir = TMP / "r3"
out_dir.mkdir()
(out_dir / "exit.txt").write_text("3")
t_crash = canary.task_probe(supervision(), out_dir, "crash", 1, 1024, 60)
(out_dir / "exit.txt").write_text("0")
t_ok = canary.task_probe(supervision(), out_dir, "ok", 1, 1024, 60)
canary.ROOT = saved_root
check("R3 crashed harness with a passing result.json -> error, not pass",
      t_crash["outcome"] == "error" and t_crash["run"]["returncode"] == 3, str(t_crash))
check("R3 harness exit 0 with passing result -> pass", t_ok["outcome"] == "pass", str(t_ok))

# --------------------------------------------------------------------------- R4 worker kinds


def stubborn(cancel):
    time.sleep(3)  # ignores cancellation
    return "late"


s4 = supervision(abort_after_s=0.2, join_timeout_s=0.3)
raises(lambda: s4.run("http", stubborn), sr.SupervisorAbort)
s4.close()
check("R4 lingering HTTP-only worker does not make cleanup unclean",
      s4.cleanup_ok and s4.close_report["workers_alive"] and not s4.close_report["process_workers_alive"],
      str(s4.close_report))
s4 = supervision(abort_after_s=0.2, join_timeout_s=0.3)
raises(lambda: s4.run("proc", stubborn, owns_processes=True), sr.SupervisorAbort)
s4.close()
check("R4 surviving process-owning worker -> cleanup unclean",
      not s4.cleanup_ok and s4.close_report["process_workers_alive"], str(s4.close_report))
check("R4 verdict reports the process-owning worker", not sr.cleanup_verdict(s4, [])["ok"])

late = {}


def late_launcher(cancel):
    time.sleep(1.0)
    try:
        with open(TMP / "late.log", "w") as lg:
            late["run"] = s5.run_tree([sys.executable, "-c", "import time; time.sleep(30)"], lg, 30)
    except RuntimeError as e:
        late["refused"] = str(e)


s5 = supervision(abort_after_s=0.2, join_timeout_s=3.0)
raises(lambda: s5.run("late", late_launcher), sr.SupervisorAbort)
s5.close()
check("R4 a worker cannot launch a process after cancel/close", "refused" in late and not s5.owned, str(late))
s6 = supervision()
with open(TMP / "mark.log", "w") as lg:
    s6.run("auto", lambda cancel: s6.run_tree([sys.executable, "-c", "pass"], lg, 30))
check("R4 run_tree marks its worker as process-owning even when undeclared",
      any(th.name == "worker:auto" for th in s6.process_workers))
s6.close()

# --------------------------------------------------------------------------- R5 surviving real engine process
survivor = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                            creationflags=subprocess.CREATE_NO_WINDOW)
try:
    rec5 = ownership.identity(psutil.Process(survivor.pid))
    c = sr.stop_and_verify_engine(StopEngine(owned={survivor.pid: rec5}), 1, engines_fn=lambda: [],
                                  port_free_fn=lambda p: True, wait_s=0.5)
    check("R5 engine process that survives stop() -> cleanup not ok",
          c["ok"] is False and c["owned_alive_after"], str(c))
finally:
    survivor.kill()
    survivor.wait(10)

# end to end: both scripts, engine.stop() raises -> exit 3, lease kept, barrier written, next run refused


class RaisingEngine:
    made = []

    def __init__(self, *a, **k):
        self.owned, self.port = {}, k.get("port", 1)
        RaisingEngine.made.append(self)

    def start(self, tick=None, timeout=0):
        if tick:
            tick("launch")
        return "m"

    def stop(self):
        raise OSError("taskkill failed")


real_sup, real_avail, real_verify = sr.Supervision, sr.available_gib, sr.verify_model
real_engines, real_port = sr.engines_running, sr.port_free
sr.Supervision = lambda policy, **kw: real_sup(policy, FakeSampler(), None, evaluator(None), interval_s=0.0,
                                               join_timeout_s=5.0)
sr.available_gib = lambda: 30.0
sr.verify_model = lambda *a, **k: {"ok": True, "reason": "test"}
sr.engines_running, sr.port_free = (lambda: []), (lambda p: True)
SAME_SECOND = "20261206-000000"  # both runs of each script below share one stamp: their receipts must not collide
saved_c = (canary.ROOT, canary.InferSSDEngine, canary.engines_running, canary.port_free, canary.stamp)
canary.ROOT = TMP / "canary-root"
canary.InferSSDEngine = RaisingEngine
canary.engines_running, canary.port_free = (lambda: []), (lambda p: True)
canary.stamp = lambda: SAME_SECOND
try:
    code = canary.main(["--skip-basic", "--port", "1"])
    c_exp = TMP / "canary-root" / "experiments"
    first_c = c_exp / f"qwen36-canary-{SAME_SECOND}" / "canary.json"
    receipt = json.loads(first_c.read_text())
    check("R5 canary: stop() exception -> exit 3, cleanup not ok", code == 3 and receipt["cleanup_ok"] is False,
          f"code={code} cleanup={receipt.get('cleanup')}")
    check("R5 canary: lease kept and recovery barrier written",
          receipt["lease_released"] is False and paths.LEASE.exists() and lease.recovery_required() is not None)
    code2 = canary.main(["--skip-basic", "--port", "1"])  # same second: no sleep needed any more (#9)
    check("R5 canary: next run refused by the barrier (exit 2)", code2 == 2)
    second_c = c_exp / f"qwen36-canary-{SAME_SECOND}-2" / "canary.json"
    check("R6 canary: same-second rerun gets its own -2 receipt; the first is not overwritten",
          second_c.exists() and json.loads(second_c.read_text())["status"] == "refused"
          and json.loads(first_c.read_text())["exit_code"] == 3,
          f"{sorted(p.name for p in c_exp.iterdir())}")
    lease.release(me)
    check("R5 barrier blocks even after the lease is released", raises(lambda: lease.acquire("x"),
                                                                        lease.RecoveryRequired))
    lease.clear_recovery(alive_fn=lambda r: False, engines_fn=lambda: [], port_free_fn=lambda p: True)

    fake_p = TMP / "prefill-root"
    for d in ("docs/evaluation.md", "docs/architecture.md", "docs/safety-policy.md"):
        (fake_p / d).parent.mkdir(parents=True, exist_ok=True)
        (fake_p / d).write_text("fixture text\n")
    saved_p = (prefill.ROOT, prefill.wait_for_room, prefill.canary.InferSSDEngine, prefill.canary.post, prefill.stamp)
    prefill.ROOT = fake_p
    prefill.wait_for_room = lambda *a, **k: (0, 30.0)
    prefill.canary.InferSSDEngine = RaisingEngine
    prefill.canary.post = lambda port, body, timeout=0: ok_request(body)
    prefill.stamp = lambda: SAME_SECOND
    try:
        code = prefill.main(["--order", "A", "--port", "1"])
        p_exp = fake_p / "experiments"
        first_p = p_exp / f"qwen36-prefill-{SAME_SECOND}" / "prefill.json"
        receipt = json.loads(first_p.read_text())
        check("R5 prefill: stop() exception -> exit 3, arm failed, lease kept, barrier written",
              code == 3 and receipt["arms"][0]["status"] == "failed" and receipt["lease_released"] is False
              and lease.recovery_required() is not None, f"code={code} {receipt.get('cleanup')}")
        check("R5 prefill: retry evidence recorded for the unproven engine",
              "engine_cleanup_retry" in receipt["arms"][0])
        code2 = prefill.main(["--order", "A", "--port", "1"])  # same second (#9)
        check("R5 prefill: next run refused by the barrier (exit 2)", code2 == 2)
        second_p = p_exp / f"qwen36-prefill-{SAME_SECOND}-2" / "prefill.json"
        check("R6 prefill: same-second rerun gets its own -2 receipt; the first is not overwritten",
              second_p.exists() and json.loads(second_p.read_text())["status"] == "refused"
              and json.loads(first_p.read_text())["exit_code"] == 3,
              f"{sorted(p.name for p in p_exp.iterdir())}")
    finally:
        (prefill.ROOT, prefill.wait_for_room, prefill.canary.InferSSDEngine, prefill.canary.post,
         prefill.stamp) = saved_p
        lease.release(me)
        lease.clear_recovery(alive_fn=lambda r: False, engines_fn=lambda: [], port_free_fn=lambda p: True)

    # receipt directory cannot be created at all: a clean refusal (exit 2) before any lease is taken, not a crash
    blocked = TMP / "blocked-root"
    blocked.mkdir()
    (blocked / "experiments").write_text("a file where the receipt parent should be\n")
    canary.ROOT = blocked
    code = canary.main(["--skip-basic", "--port", "1"])
    check("R6 canary: receipt directory write failure -> exit 2, no lease taken",
          code == 2 and not paths.LEASE.exists() and lease.recovery_required() is None, f"code={code}")
    saved_p2 = prefill.ROOT
    prefill.ROOT = blocked
    try:
        code = prefill.main(["--order", "A", "--port", "1"])
    finally:
        prefill.ROOT = saved_p2
    check("R6 prefill: receipt directory write failure -> exit 2, no lease taken",
          code == 2 and not paths.LEASE.exists(), f"code={code}")
finally:
    sr.Supervision, sr.available_gib, sr.verify_model = real_sup, real_avail, real_verify
    sr.engines_running, sr.port_free = real_engines, real_port
    canary.ROOT, canary.InferSSDEngine, canary.engines_running, canary.port_free, canary.stamp = saved_c

# --------------------------------------------------------------------------- R6 unique receipt directories (#9)
r6 = TMP / "r6"
fixed = lambda: SAME_SECOND  # noqa: E731
made = [sr.new_run_dir(r6, "qwen36-canary", fixed) for _ in range(3)]
check("R6 same-second sequential: base name kept, then -2, -3",
      [p.name for p in made] == [f"qwen36-canary-{SAME_SECOND}", f"qwen36-canary-{SAME_SECOND}-2",
                                 f"qwen36-canary-{SAME_SECOND}-3"], f"{[p.name for p in made]}")
check("R6 replay compatibility: every name still matches qwen36-canary-*",
      sorted(r6.glob("qwen36-canary-*")) == sorted(made))

import threading as _th  # noqa: E402
r6t, got, gate = TMP / "r6-threads", [], _th.Barrier(16)


def racer():
    gate.wait()
    got.append(sr.new_run_dir(r6t, "qwen36-prefill", fixed))


ths = [_th.Thread(target=racer) for _ in range(16)]
for t in ths:
    t.start()
for t in ths:
    t.join(10)
check("R6 same-second threads: 16 racing runs get 16 distinct directories",
      len(got) == 16 and len(set(got)) == 16 and len(list(r6t.iterdir())) == 16, f"{len(got)} {len(set(got))}")

# separate processes racing on one stamp: mkdir is exclusive across processes too
r6p = TMP / "r6-procs"
racer_src = ("import sys; sys.path[:0] = [sys.argv[1], sys.argv[2]]; import supervised_run as sr; "
             f"print(sr.new_run_dir(sys.argv[3], 'qwen36-trial', lambda: '{SAME_SECOND}').name)")
procs = [subprocess.Popen([sys.executable, "-B", "-c", racer_src, str(ROOT), str(HERE), str(r6p)],
                          stdout=subprocess.PIPE, text=True,
                          env={**os.environ, "HERMESLAB_STATE": str(TMP / "state")}) for _ in range(6)]
names = [p.communicate(timeout=60)[0].strip() for p in procs]
check("R6 same-second processes: 6 racing processes get 6 distinct directories",
      all(p.returncode == 0 for p in procs) and len(set(names)) == 6 and len(list(r6p.iterdir())) == 6, f"{names}")

# exhaustion: a clean ReceiptDirError, and existing receipts are left untouched
(made[0] / "canary.json").write_text('{"keep": true}')
check("R6 exhausted suffixes -> ReceiptDirError, nothing overwritten",
      raises(lambda: sr.new_run_dir(r6, "qwen36-canary", fixed, max_attempts=3), sr.ReceiptDirError)
      and json.loads((made[0] / "canary.json").read_text()) == {"keep": True} and len(list(r6.iterdir())) == 3)

# write failure: the parent is a file -> ReceiptDirError (an OSError subclass), not an uncaught FileExistsError
(TMP / "r6-file").write_text("x")
check("R6 write failure -> ReceiptDirError",
      raises(lambda: sr.new_run_dir(TMP / "r6-file", "qwen36-canary", fixed), sr.ReceiptDirError)
      and raises(lambda: sr.new_run_dir(TMP / "r6-file" / "sub", "qwen36-canary", fixed), sr.ReceiptDirError))


print("ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
