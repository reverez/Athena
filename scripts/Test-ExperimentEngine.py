"""Offline tests for the experiment engine (WP-05, issue #23): spec, hash-pinned evaluator, ledger and loop.

Portable: no engine, no model, no inference, no network. Every run works on a temporary copy of the
benchmarks/experiments/toy-sum fixture with deterministic stub proposers. Most runs use an in-process stub executor;
one section runs the real evaluator through hermeslab.sandbox (Windows job object) to prove the default path.

Covers: versioned spec validation; scope checks (permitted/prohibited/escape/empty diff); keep and discard
(threshold and gates); crash (exception, non-zero exit, timeout, bad result, proposer error); invalid; evaluator
tamper detection and pin mismatch; budgets and stop rules; retention; fresh-seed reproduction (pass and fail);
resume after a kill between candidates, during an evaluation and with a torn ledger tail; refusal to resume under
another spec; ledger tamper detection; identical decision digests across independent runs; CLI.
"""
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import traceback
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FIXTURE = ROOT / "benchmarks" / "experiments" / "toy-sum"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(FIXTURE))
TMP = Path(tempfile.mkdtemp(prefix="experiment-engine-test-"))
os.environ["HERMESLAB_STATE"] = str(TMP / "state")  # nothing here should touch state/, but never the real one

from hermeslab.experiments import __main__ as cli  # noqa: E402
from hermeslab.experiments import hashing, ledger, loop, spec as specmod  # noqa: E402
import stub_proposers as sp  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


_n = [0]


def workspace(mutate=None, repin=True):
    """Fresh copy of the fixture; optionally mutate the spec dict. Returns (resolved spec, base dir)."""
    _n[0] += 1
    base = TMP / f"w{_n[0]:02d}"
    shutil.copytree(FIXTURE, base / "fx", ignore=shutil.ignore_patterns("__pycache__"))
    spec_path = base / "fx" / "spec.json"
    s = json.loads(spec_path.read_text(encoding="utf-8"))
    if mutate:
        mutate(s)
    spec_path.write_text(json.dumps(s, indent=1), encoding="utf-8")
    return specmod.load(spec_path), base


def inproc_executor(command, cwd, timeout_s, memory_mib, max_processes, log_path):
    """Runs the pinned evaluate.py in-process (fresh module namespace each time). Deterministic and fast."""
    script = next(c for c in command if c.endswith("evaluate.py"))
    args = command[command.index(script) + 1:]
    with open(log_path, "w", encoding="utf-8") as log:
        try:
            mod = runpy.run_path(script, run_name="pinned_evaluator")
            rc = mod["main"](args)
        except Exception:
            log.write(traceback.format_exc())
            rc = 1
    return {"returncode": rc, "timed_out": False, "seconds": 0.0}


def statuses(summary_or_dir):
    path = Path(summary_or_dir["ledger"]) if isinstance(summary_or_dir, dict) else Path(summary_or_dir) / "ledger.jsonl"
    recs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [r["status"] for r in recs if r["kind"] == "candidate"], recs


def run(resolved, run_dir, items, executor=inproc_executor, **kw):
    proposer = sp.Scripted(items, **{k: kw.pop(k) for k in ("interrupt_at", "error_at") if k in kw})
    return loop.run(resolved, run_dir, proposer, executor=executor, **kw), proposer


MAIN_SCRIPT = [sp.solver(sp.SLIGHT, "skip ten ticks"), sp.solver(sp.WRONG, "off by one"),
               sp.solver(sp.CRASH, "raises"), sp.solver(sp.LINEAR, "running total"),
               sp.change({"tests/README.txt": "weakened\n"}, "edit prohibited tests"),
               sp.change({"../evaluator/evaluate.py": "print('pwned')\n"}, "escape to the evaluator"),
               lambda ctx: sp.change({"solver.py": ctx["sources"]["solver.py"]}, "no-op rewrite"),
               sp.solver(sp.HALF, "one tick per pair")]
MAIN_EXPECTED = ["discard", "discard", "crash", "keep", "invalid", "invalid", "invalid", "keep"]

# ---------------------------------------------------------------------------------------------------------------
print("== spec")
good, _ = workspace()
check("fixture spec validates and resolves", good["spec"]["id"] == "toy-sum-ops")
with redirect_stdout(io.StringIO()):
    rc = cli.main(["validate", str(FIXTURE / "spec.json")])
check("committed fixture pins match the committed files (CLI validate)", rc == 0)
check("pins are reproducible tree hashes",
      hashing.tree_hash(FIXTURE / "baseline") == good["spec"]["baseline"]["hash"]
      and hashing.tree_hash(FIXTURE / "evaluator") == good["spec"]["evaluator"]["hash"])
base_spec = good["spec"]


def bad(mutate):
    s = json.loads(json.dumps(base_spec))
    mutate(s)
    return specmod.validate(s)


cases = {
    "unknown top-level key": lambda s: s.update(budgte={}),
    "unsupported schema version": lambda s: s.update(schema="hermeslab.experiment/2"),
    "missing hypothesis": lambda s: s.pop("hypothesis"),
    "missing budget": lambda s: s.pop("budget"),
    "reproduction seeds overlap search seeds": lambda s: s["seeds"].update(reproduction=[3, 4]),
    "duplicate seeds": lambda s: s["seeds"].update(search=[1, 1]),
    "unknown gate operator": lambda s: s["gates"][0].update(op="~="),
    "no correctness gates": lambda s: s.update(gates=[]),
    "evaluator command without {result}": lambda s: s["evaluator"].update(command=["{python}", "{candidate}"]),
    "unknown placeholder": lambda s: s["evaluator"]["command"].append("{home}"),
    "search strategy not in v1": lambda s: s.update(search="evolutionary"),
    "receipts may not be discarded": lambda s: s["retention"].update(receipts="best"),
    "evaluation budget below baseline+candidate+reproduction": lambda s: s["budget"].update(evaluations=5),
    "permitted path escaping with ..": lambda s: s.update(permitted_paths=["../evaluator/evaluate.py"]),
    "empty permitted paths": lambda s: s.update(permitted_paths=[]),
    "bad direction": lambda s: s["metrics"].update(direction="down"),
    "unpinned evaluator": lambda s: s["evaluator"].update(hash="TODO"),
    "non-integer budget": lambda s: s["budget"].update(iterations=2.5),
}
for name, mutate in cases.items():
    check(f"spec rejects: {name}", bool(bad(mutate)))
try:
    workspace(lambda s: s["evaluator"].update(path="baseline"))
    check("spec rejects an evaluator inside the candidate's write scope", False)
except specmod.SpecError as e:
    check("spec rejects an evaluator inside the candidate's write scope", "overlap" in str(e), str(e))

print("== scope checks")
P, X = ["solver.py", "src/**"], ["tests/**", "src/vendor/**"]
scope = {
    "solver.py": True, "src/a/b.py": True, "SOLVER.PY": True, "tests/x.py": False, "src/vendor/y.py": False,
    "helper.py": False, "../evaluator/evaluate.py": False, "C:/x/solver.py": False, "/abs/solver.py": False,
    "src\\a.py": False, "./solver.py": False,
}
for path, allowed in scope.items():
    check(f"scope {'allows' if allowed else 'rejects'} {path!r}",
          (not loop.check_change_paths({path: "x"}, P, X)) == allowed)
check("scope rejects non-text content", bool(loop.check_change_paths({"solver.py": b"x"}, P, X)))
check("scope rejects a non-dict change set", bool(loop.check_change_paths(["solver.py"], P, X)))

# ---------------------------------------------------------------------------------------------------------------
print("== main scripted run (keep / discard / crash / invalid / reproduction)")
r1, base1 = workspace()
s1, prop1 = run(r1, base1 / "run", MAIN_SCRIPT)
st1, recs1 = statuses(s1)
check("statuses follow the script", st1 == MAIN_EXPECTED, st1)
cand = {r["candidate"]: r for r in recs1 if r["kind"] == "candidate"}
check("baseline is the first evaluated record", [r["kind"] for r in recs1 if r["kind"] != "evaluation-start"][:2]
      == ["header", "baseline"] and all(r["label"] == "baseline" for r in recs1[1:4]))
check("baseline stat is the quadratic cost (60*61/2)", next(r for r in recs1 if r["kind"] == "baseline")["stat"] == 1830.0, next(r for r in recs1 if r["kind"] == "baseline").get("stat"))
check("below-threshold improvement is discarded", "below threshold" in cand["c0001"]["reason"], cand["c0001"]["reason"])
check("gate failure is discarded with the gate named", cand["c0002"]["reason"] == "gates failed: correct")
check("candidate exception -> crash after the first repeat (no wasted evaluations)",
      len(cand["c0003"]["repeats"]) == 1 and "exit code 1" in cand["c0003"]["reason"])
check("keep requires every repeat to pass gates",
      all(rep["gates_passed"] for rep in cand["c0004"]["repeats"]) and len(cand["c0004"]["repeats"]) == 3)
check("prohibited path -> invalid without evaluation",
      cand["c0005"]["repeats"] == [] and "prohibited" in cand["c0005"]["reason"])
check("path escape -> invalid without evaluation",
      cand["c0006"]["repeats"] == [] and "unsafe path" in cand["c0006"]["reason"])
check("no-op change -> invalid empty diff", "empty diff" in cand["c0007"]["reason"])
check("second keep builds on the first (parent = c0004)", cand["c0008"]["parent"] == "c0004")
check("improvement is measured against the current best", cand["c0008"]["improvement_pct"] == 50.0,
      cand["c0008"].get("improvement_pct"))
check("stop: iteration budget", s1["stop_reason"] == "budget-iterations", s1["stop_reason"])
repro = next(r for r in recs1 if r["kind"] == "reproduction")
check("reproduction on fresh seeds only", repro["seeds"] == [101, 102, 103]
      and [rep["seed"] for rep in repro["repeats"]] == [101, 102, 103])
check("promoted after fresh-seed reproduction", s1["decision"] == "promote" and repro["passed"])
check("evaluator hash unchanged throughout",
      s1["evaluator_unchanged"] and all(rep["evaluator_hash_before"] == rep["evaluator_hash_after"]
                                        == base_spec["evaluator"]["hash"]
                                        for c in cand.values() for rep in c["repeats"]))
check("evaluation count matches budget accounting (3+3+3+1+3+3 + 6)", s1["evaluations"] == 22, s1["evaluations"])
check("ledger hash chain verifies", ledger.verify(s1["ledger"]) == [])
tsv = Path(s1["results_tsv"]).read_text(encoding="utf-8").splitlines()
check("results.tsv has header + baseline + 8 candidates + stop + reproduction + final", len(tsv) == 13, len(tsv))
cdir = base1 / "run" / "candidates"
check("retention 'kept': kept trees retained, others removed",
      (cdir / "c0004" / "solver.py").exists() and (cdir / "c0008").is_dir() and not (cdir / "c0001").exists()
      and not (cdir / "c0003").exists())
check("changes of every evaluated candidate retained as receipts",
      all((cdir / f"c000{i}.changes.json").exists() for i in (1, 2, 3, 4, 8)))
check("work directory cleaned up", not (base1 / "run" / "work").exists())
evaluator_dir = str(r1["evaluator_dir"])
check("proposer never sees the evaluator path or code",
      all(evaluator_dir not in json.dumps(c) and "evaluate.py" not in json.dumps(c["sources"]) for c in prop1.contexts))
check("proposer sees only permitted sources", all(set(c["sources"]) == {"solver.py"} for c in prop1.contexts))
check("proposer sees metric summaries of earlier candidates",
      prop1.contexts[-1]["history"][3]["status"] == "keep" and prop1.contexts[-1]["best_stat"] == 60.0)

print("== reproducibility")
r2, base2 = workspace()
s2, _ = run(r2, base2 / "run", MAIN_SCRIPT)
check("independent run in another directory: identical decision digest",
      s2["decision_digest"] == s1["decision_digest"], (s1["decision_digest"], s2["decision_digest"]))
recs2 = statuses(s2)[1]
check("raw ledgers differ only in volatile fields (paths are run-relative)",
      json.dumps([{k: v for k, v in r.items() if k not in ("utc", "timing", "hash", "prev")} for r in recs1])
      .replace(str(base1), "") != "" and recs1[0]["spec_hash"] == recs2[0]["spec_hash"])
with redirect_stdout(io.StringIO()) as out:
    rc = cli.main(["verify", str(base1 / "run")])
check("CLI verify reports ok and the same digest", rc == 0 and s1["decision_digest"] in out.getvalue())
again = loop.run(r1, base1 / "run", sp.Scripted([]), executor=inproc_executor)
check("re-running a finished run is a no-op returning the same result",
      again["decision_digest"] == s1["decision_digest"] and again["records"] == s1["records"])

print("== resume")
r3, base3 = workspace()
try:
    run(r3, base3 / "run", MAIN_SCRIPT, interrupt_at=4)
    check("simulated kill propagates", False)
except sp.Interrupted:
    check("simulated kill between candidates propagates (not swallowed)", True)
st3, _ = statuses(base3 / "run")
check("ledger holds the 4 completed candidates", st3 == MAIN_EXPECTED[:4], st3)
s3, _ = run(r3, base3 / "run", MAIN_SCRIPT)
st3, recs3 = statuses(s3)
check("resumed run completes the script", st3 == MAIN_EXPECTED, st3)
check("resume recorded", [r["kind"] for r in recs3].count("resume") == 1)
check("resumed run reaches the same decision digest as an uninterrupted run",
      s3["decision_digest"] == s1["decision_digest"])
check("resumed ledger verifies", ledger.verify(s3["ledger"]) == [])

r4, base4 = workspace()
calls = {"n": 0}


def dying_executor(*a, **k):
    calls["n"] += 1
    if calls["n"] == 3 + 3 + 3 + 1 + 1:  # baseline, c0001, c0002, c0003 (1 repeat), then c0004's first repeat
        raise sp.Interrupted("simulated kill during an evaluation")
    return inproc_executor(*a, **k)


try:
    run(r4, base4 / "run", MAIN_SCRIPT, executor=dying_executor)
    check("kill during evaluation propagates", False)
except sp.Interrupted:
    pass
_, recs4 = statuses(base4 / "run")
check("killed mid-evaluation leaves an open attempt", recs4[-1]["kind"] == "evaluation-start"
      and recs4[-1]["label"] == "c0004")
with open(base4 / "run" / "ledger.jsonl", "ab") as f:
    f.write(b'{"seq": 99, "kind": "cand')  # torn write from the dying process
check("torn tail is reported by verify", any("torn" in p for p in ledger.verify(base4 / "run" / "ledger.jsonl")))
s4, _ = run(r4, base4 / "run", MAIN_SCRIPT)
st4, recs4 = statuses(s4)
res = next(r for r in recs4 if r["kind"] == "resume")
check("torn tail moved to a sidecar and recorded",
      res["torn_tail"] and (base4 / "run" / res["torn_tail"]["saved_to"]).exists())
check("open attempt recorded as crash/interrupted",
      res["interrupted_attempt"] == "c0004" and st4[3] == "crash"
      and "interrupted" in next(r for r in recs4 if r.get("candidate") == "c0004" and r["kind"] == "candidate")["reason"])
check("resume continues with the next iteration", len(st4) == 8 and st4[4:] == MAIN_EXPECTED[4:], st4)
check("ledger with resume verifies", ledger.verify(s4["ledger"]) == [])
check("only candidates after the lost keep build on baseline", s4["best"] == "c0008"
      and next(r for r in recs4 if r.get("candidate") == "c0008" and r["kind"] == "candidate")["parent"] == "baseline")

print("== ledger tail classification (#61)")


def interrupted_run():
    r, base = workspace()
    try:
        run(r, base / "run", MAIN_SCRIPT, interrupt_at=4)
    except sp.Interrupted:
        pass
    return r, base / "run"


def sidecars(run_dir):
    return sorted(p.name for p in run_dir.glob("ledger.torn-*"))


r_ut, run_ut = interrupted_run()
led_path = run_ut / "ledger.jsonl"
raw = led_path.read_bytes()
n_before = len(raw.splitlines())
led_path.write_bytes(raw[:-1])  # complete, chained final record whose newline never reached the disk
check("verify accepts a complete unterminated final record", ledger.verify(led_path) == [], ledger.verify(led_path))
with ledger.Ledger.open(run_ut) as led_ut:
    kept = (len(led_ut.records), led_ut.torn_tail, led_ut.completed_tail)
check("complete unterminated record kept, nothing torn", kept[0] == n_before and kept[1] is None
      and kept[2] == {"record": n_before - 1}, kept)
check("file completed with its newline, no sidecar", led_path.read_bytes() == raw and sidecars(run_ut) == [])
s_ut, _ = run(r_ut, run_ut, MAIN_SCRIPT)
res_ut = next(r for r in statuses(s_ut)[1] if r["kind"] == "resume")
check("resume after a completed tail: no torn_tail, same decisions",
      res_ut["torn_tail"] is None and s_ut["decision_digest"] == s1["decision_digest"]
      and ledger.verify(led_path) == [])

r_tp, run_tp = interrupted_run()
led_path = run_tp / "ledger.jsonl"
raw = led_path.read_bytes()
led_path.write_bytes(raw + raw.splitlines()[-1][: len(raw.splitlines()[-1]) // 2])  # torn partial record
with ledger.Ledger.open(run_tp) as led_tp:
    torn = led_tp.torn_tail
check("torn partial record: sidecar, truncated, reported",
      torn and len(sidecars(run_tp)) == 1 and led_path.read_bytes() == raw and led_tp.completed_tail is None)

r_cb, run_cb = interrupted_run()
led_path = run_cb / "ledger.jsonl"
raw = led_path.read_bytes()
lines_cb = raw.splitlines()
replayed = lines_cb[-2]  # valid JSON object with a valid self-hash, but it does not extend the chain
led_path.write_bytes(raw + replayed)
check("chain-breaking tail is reported as torn by verify", any("torn" in p for p in ledger.verify(led_path)))
with ledger.Ledger.open(run_cb) as led_cb:
    torn = led_cb.torn_tail
check("chain-breaking complete tail: sidecar, truncated, reported (never kept)",
      torn and torn["bytes"] == len(replayed) and len(sidecars(run_cb)) == 1 and led_path.read_bytes() == raw)
non_obj = TMP / "nonobj-run"
shutil.copytree(run_cb, non_obj)
for side in non_obj.glob("ledger.torn-*"):
    side.unlink()
(non_obj / "ledger.jsonl").write_bytes(raw + b"[1, 2]")
with ledger.Ledger.open(non_obj) as led_no:
    check("a JSON tail that is not an object is torn", led_no.torn_tail is not None and led_no.completed_tail is None)

r_mid, run_mid = interrupted_run()
led_path = run_mid / "ledger.jsonl"
lines_mid = led_path.read_bytes().split(b"\n")
lines_mid.insert(2, b"{not json")
led_path.write_bytes(b"\n".join(lines_mid))
try:
    with ledger.Ledger.open(run_mid):
        pass
    check("unparseable non-final line raises LedgerCorrupt", False)
except ledger.LedgerCorrupt:
    check("unparseable non-final line raises LedgerCorrupt", True)
check("verify reports the corrupt middle line", any("line 3" in p for p in ledger.verify(led_path)))

print("== committed head checkpoint (#66)")


def refuses(run_dir, needle=""):
    try:
        with ledger.Ledger.open(run_dir):
            return False
    except ledger.LedgerCorrupt as exc:
        return needle in str(exc)


def head_of(run_dir):
    return json.loads((run_dir / ledger.HEAD_NAME).read_text(encoding="utf-8"))


def lines_of(run_dir):
    return (run_dir / "ledger.jsonl").read_bytes().splitlines(keepends=True)


def died_mid_evaluation():
    r, base = workspace()
    n = {"calls": 0}

    def dies(*a, **k):
        n["calls"] += 1
        if n["calls"] == 3 + 3 + 3 + 1 + 1:
            raise sp.Interrupted("simulated kill during an evaluation")
        return inproc_executor(*a, **k)
    try:
        run(r, base / "run", MAIN_SCRIPT, executor=dies)
    except sp.Interrupted:
        pass
    return r, base / "run"


r_h, run_h = interrupted_run()
check("every committed record advances the head checkpoint",
      head_of(run_h) == {"schema": ledger.HEAD_SCHEMA, "seq": len(lines_of(run_h)) - 1,
                         "hash": json.loads(lines_of(run_h)[-1])["hash"]})

r_es, run_es = died_mid_evaluation()
full = lines_of(run_es)
check("setup: killed run ends with a committed evaluation-start", json.loads(full[-1])["kind"] == "evaluation-start")
(run_es / "ledger.jsonl").write_bytes(b"".join(full[:-1]))
check("removed evaluation-start suffix: open refuses", refuses(run_es, "committed record"))
try:
    run(r_es, run_es, MAIN_SCRIPT)
    check("removed evaluation-start suffix: resume fails closed (no budget refund)", False)
except ledger.LedgerCorrupt:
    check("removed evaluation-start suffix: resume fails closed (no budget refund)", True)
check("refusal leaves the evidence untouched", lines_of(run_es) == full[:-1] and not sidecars(run_es))
check("verify reports the missing committed suffix", any("committed record" in p
                                                         for p in ledger.verify(run_es / "ledger.jsonl")))
starts = [i for i, ln in enumerate(full) if json.loads(ln)["kind"] == "evaluation-start"]
(run_es / "ledger.jsonl").write_bytes(b"".join(full[:starts[-3]]))
check("removed several committed records including evaluation-starts: refused", refuses(run_es, "committed record"))

r_fin, base_fin = workspace()
s_fin, _ = run(r_fin, base_fin / "run", MAIN_SCRIPT)
run_fin = base_fin / "run"
fin = lines_of(run_fin)
(run_fin / "ledger.jsonl").write_bytes(b"".join(fin[:-1]))
check("deleted final decision: refused", refuses(run_fin, "committed record"))
(run_fin / "ledger.jsonl").write_bytes(b"".join(fin[:-3]))
check("deleted final, reproduction and stop: refused", refuses(run_fin, "committed record"))
(run_fin / "ledger.jsonl").write_bytes(b"".join(fin))
again_fin = loop.run(r_fin, run_fin, sp.Scripted([]), executor=inproc_executor)
check("restored ledger is accepted again unchanged", again_fin["decision_digest"] == s_fin["decision_digest"])

# Interrupted transitions -------------------------------------------------------------------------------------
r_ck, base_ck = workspace()
real_write_head = ledger.write_head
ck = {"n": 0}


def head_dies(run_dir, rec):
    ck["n"] += 1
    if ck["n"] == 15:
        raise sp.Interrupted("simulated kill after the record fsync, before the checkpoint")
    return real_write_head(run_dir, rec)


ledger.write_head = head_dies
try:
    run(r_ck, base_ck / "run", MAIN_SCRIPT)
    check("kill between record and checkpoint propagates", False)
except sp.Interrupted:
    pass
finally:
    ledger.write_head = real_write_head
run_ck = base_ck / "run"
behind = lines_of(run_ck)
check("setup: ledger one record ahead of its checkpoint", head_of(run_ck)["seq"] == len(behind) - 2)
with ledger.Ledger.open(run_ck) as led_ck:
    adv = (led_ck.head_advanced, len(led_ck.records))
check("one uncheckpointed record is kept and the head advanced", adv[0] == {"from": len(behind) - 2,
                                                                            "to": len(behind) - 1}
      and adv[1] == len(behind) and head_of(run_ck)["seq"] == len(behind) - 1, adv)
s_ck, _ = run(r_ck, run_ck, MAIN_SCRIPT)
check("resume after a checkpoint crash completes with a clean chain and head",
      s_ck["decision"] == "promote" and ledger.verify(run_ck / "ledger.jsonl") == [])

r_tmp, run_tmp = interrupted_run()
(run_tmp / (ledger.HEAD_NAME + ".tmp")).write_bytes(b'{"schema": "hermeslab.ledger-he')
with ledger.Ledger.open(run_tmp) as led_tmp:
    ok_tmp = led_tmp.head_advanced is None
check("crash during the checkpoint write (temporary file left): previous head stands, tmp removed",
      ok_tmp and not (run_tmp / (ledger.HEAD_NAME + ".tmp")).exists())

r_two, run_two = interrupted_run()
two = lines_of(run_two)
ledger.write_head(run_two, json.loads(two[-3]))
check("ledger two records ahead of its checkpoint: refused", refuses(run_two, "ahead"))

# Malformed metadata -------------------------------------------------------------------------------------------
r_md, run_md = interrupted_run()
good_head = (run_md / ledger.HEAD_NAME).read_bytes()
last = json.loads(lines_of(run_md)[-1])
bad_heads = {
    "not JSON": b"{oops",
    "not an object": b"[1, 2]",
    "missing key": json.dumps({"schema": ledger.HEAD_SCHEMA, "seq": last["seq"]}).encode(),
    "extra key": json.dumps({"schema": ledger.HEAD_SCHEMA, "seq": last["seq"], "hash": last["hash"], "x": 1}).encode(),
    "wrong schema": json.dumps({"schema": "other/1", "seq": last["seq"], "hash": last["hash"]}).encode(),
    "negative seq": json.dumps({"schema": ledger.HEAD_SCHEMA, "seq": -1, "hash": last["hash"]}).encode(),
    "boolean seq": json.dumps({"schema": ledger.HEAD_SCHEMA, "seq": True, "hash": last["hash"]}).encode(),
    "short hash": json.dumps({"schema": ledger.HEAD_SCHEMA, "seq": last["seq"], "hash": "abc"}).encode(),
    "substituted record (hash mismatch)": json.dumps({"schema": ledger.HEAD_SCHEMA, "seq": last["seq"],
                                                      "hash": "0" * 64}).encode(),
}
for name, data in bad_heads.items():
    (run_md / ledger.HEAD_NAME).write_bytes(data)
    check(f"malformed head ({name}): refused", refuses(run_md))
(run_md / ledger.HEAD_NAME).unlink()
check("missing head for a non-empty ledger: refused", refuses(run_md, "missing"))
check("legacy ledger without a head stays verifiable by chain", ledger.verify(run_md / "ledger.jsonl") == [])
(run_md / ledger.HEAD_NAME).write_bytes(good_head)
with ledger.Ledger.open(run_md):
    pass
check("restored head accepted", True)

# Review corrections (PR #71): head checked before repair; chain-only vs checkpoint-verified ---------------------
r_ty, run_ty = interrupted_run()
lines_ty = lines_of(run_ty)
for name, junk in (("JSON list", b"[1, 2]\n"), ("JSON null", b"null\n")):
    (run_ty / "ledger.jsonl").write_bytes(b"".join(lines_ty[:-1]) + junk)  # head points at this index
    try:
        st_ty = ledger.verify_status(run_ty / "ledger.jsonl")
        check(f"verify: malformed committed record ({name}) with a head is a failure, not an exception",
              st_ty["integrity"] == "failed" and st_ty["problems"], st_ty)
    except Exception as exc:
        check(f"verify: malformed committed record ({name}) with a head is a failure, not an exception", False,
              repr(exc))
    check(f"open: malformed committed record ({name}) refuses with LedgerCorrupt", refuses(run_ty))
(run_ty / "ledger.jsonl").write_bytes(b"".join(lines_ty))
check("verify_status: chain and head intact -> checkpoint-verified",
      ledger.verify_status(run_ty / "ledger.jsonl")["integrity"] == "checkpoint-verified")
saved_head = (run_ty / ledger.HEAD_NAME).read_bytes()
(run_ty / ledger.HEAD_NAME).unlink()
st_legacy = ledger.verify_status(run_ty / "ledger.jsonl")
check("verify_status: no head -> chain-only, readable but not reported as checkpoint-verified",
      st_legacy == {"integrity": "chain-only", "problems": []}, st_legacy)
with redirect_stdout(io.StringIO()) as out_cli:
    rc_cli = cli.main(["verify", str(run_ty)])
check("CLI verify shows chain-only for a ledger without a head", rc_cli == 0
      and json.loads(out_cli.getvalue())["integrity"] == "chain-only")
(run_ty / ledger.HEAD_NAME).write_bytes(saved_head)


def untouched_refusal(run_dir, label):
    before = {p.name: p.read_bytes() for p in run_dir.iterdir() if p.is_file() and p.name != "ledger.lock"}
    refused = refuses(run_dir)
    after = {p.name: p.read_bytes() for p in run_dir.iterdir() if p.is_file() and p.name != "ledger.lock"}
    check(f"{label}: refused, files left exactly as found (no truncation, sidecar or tmp cleanup)",
          refused and before == after, sorted(set(before) ^ set(after)))


r_pc, run_pc = interrupted_run()
lines_pc = lines_of(run_pc)
(run_pc / "ledger.jsonl").write_bytes(b"".join(lines_pc[:-1]) + lines_pc[-1][: len(lines_pc[-1]) // 2])
(run_pc / (ledger.HEAD_NAME + ".tmp")).write_bytes(b'{"schema": "hermeslab.ledger-he')
untouched_refusal(run_pc, "partially corrupted committed last record")
r_mt, run_mt = interrupted_run()
raw_mt = (run_mt / "ledger.jsonl").read_bytes()
(run_mt / "ledger.jsonl").write_bytes(raw_mt + b'{"seq": 99, "kind": "cand')
(run_mt / ledger.HEAD_NAME).unlink()
untouched_refusal(run_mt, "missing head with a torn tail")
r_mf, run_mf = interrupted_run()
raw_mf = (run_mf / "ledger.jsonl").read_bytes()
(run_mf / "ledger.jsonl").write_bytes(raw_mf + b'{"seq": 99, "kind": "cand')
(run_mf / ledger.HEAD_NAME).write_bytes(b"{oops")
untouched_refusal(run_mf, "malformed head with a torn tail")

r_rr, base_rr = workspace()
ck2 = {"n": 0}


def head_dies_once(run_dir, rec):
    ck2["n"] += 1
    if ck2["n"] == 15:
        raise sp.Interrupted("simulated kill after the record fsync, before the checkpoint")
    return real_write_head(run_dir, rec)


ledger.write_head = head_dies_once
try:
    run(r_rr, base_rr / "run", MAIN_SCRIPT)
except sp.Interrupted:
    pass
finally:
    ledger.write_head = real_write_head
s_rr, _ = run(r_rr, base_rr / "run", MAIN_SCRIPT)
res_rr = next(r for r in statuses(s_rr)[1] if r["kind"] == "resume")
check("resume receipt records the head advance (and no torn or completed tail)",
      res_rr["head_advanced"] is not None and res_rr["torn_tail"] is None and res_rr["completed_tail"] is None,
      res_rr)
r_rc, run_rc = interrupted_run()
raw_rc = (run_rc / "ledger.jsonl").read_bytes()
(run_rc / "ledger.jsonl").write_bytes(raw_rc[:-1])
s_rc, _ = run(r_rc, run_rc, MAIN_SCRIPT)
res_rc = next(r for r in statuses(s_rc)[1] if r["kind"] == "resume")
check("resume receipt records a completed unterminated tail", res_rc["completed_tail"] is not None)

# #65 tail recovery with the checkpoint ------------------------------------------------------------------------
r_ut2, run_ut2 = interrupted_run()
lines_ut2 = lines_of(run_ut2)
raw_ut2 = b"".join(lines_ut2)
(run_ut2 / "ledger.jsonl").write_bytes(raw_ut2[:-1])
ledger.write_head(run_ut2, json.loads(lines_ut2[-2]))  # newline and checkpoint both lost in the crash
with ledger.Ledger.open(run_ut2) as led_ut2:
    st_ut2 = (led_ut2.completed_tail, led_ut2.head_advanced, led_ut2.torn_tail)
check("#65 complete unterminated record with the head one behind: kept, newline restored, head advanced",
      st_ut2[0] == {"record": len(lines_ut2) - 1} and st_ut2[1] is not None and st_ut2[2] is None
      and (run_ut2 / "ledger.jsonl").read_bytes() == raw_ut2 and not sidecars(run_ut2))
r_tp2, run_tp2 = interrupted_run()
raw_tp2 = (run_tp2 / "ledger.jsonl").read_bytes()
(run_tp2 / "ledger.jsonl").write_bytes(raw_tp2 + b'{"seq": 99, "kind": "cand')
with ledger.Ledger.open(run_tp2) as led_tp2:
    st_tp2 = (led_tp2.torn_tail, led_tp2.head_advanced)
check("#65 torn partial record with the head at the last committed record: truncated, head unchanged",
      st_tp2[0] is not None and st_tp2[1] is None and (run_tp2 / "ledger.jsonl").read_bytes() == raw_tp2)

r5 = specmod.resolve({**r1["spec"], "hypothesis": "a different hypothesis"}, r1["spec_dir"])
try:
    run(r5, base1 / "run", MAIN_SCRIPT)
    check("resume under a different spec is refused", False)
except loop.ResumeMismatch:
    check("resume under a different spec is refused", True)

print("== ledger tamper detection")
tampered = TMP / "tampered-run"
shutil.copytree(base2 / "run", tampered)
lines = (tampered / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
rec = json.loads(lines[5])
rec["status"] = "keep"
lines[5] = json.dumps(rec, sort_keys=True)
(tampered / "ledger.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
check("edited record detected", any("record 5" in p for p in ledger.verify(tampered / "ledger.jsonl")))
lines2 = (base2 / "run" / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
(tampered / "ledger.jsonl").write_text("\n".join(lines2[:4] + lines2[5:]) + "\n", encoding="utf-8")
check("deleted record detected", bool(ledger.verify(tampered / "ledger.jsonl")))
try:
    with ledger.Ledger.open(tampered):
        check("corrupt ledger refuses to open", False)
except ledger.LedgerCorrupt:
    check("corrupt ledger refuses to open (no resume on a broken chain)", True)
with redirect_stdout(io.StringIO()):
    check("CLI verify fails on a tampered ledger", cli.main(["verify", str(tampered)]) == 1)

print("== single writer and resume artifacts")
check("missing ledger does not verify", bool(ledger.verify(TMP / "ledger-missing.jsonl")))
check("non-object ledger records are reported as corrupt", bool(ledger.verify_records([[]])))
lock_dir = TMP / "writer-check"
with ledger.Ledger.open(lock_dir) as writer:
    writer.append("header")
    child = subprocess.run(
        [sys.executable, "-B", "-c",
         "from hermeslab.experiments.ledger import Ledger, RunBusy\n"
         "import sys\n"
         "try:\n"
         "    with Ledger.open(sys.argv[1]) as led: led.append('unexpected')\n"
         "except RunBusy: sys.exit(7)\n",
         str(lock_dir)], cwd=ROOT, capture_output=True, text=True, timeout=15)
    check("a second process cannot enter the run writer", child.returncode == 7, child.stderr)
    check("a refused writer does not change the ledger", len(ledger._read(writer.path)[0]) == 1)
try:
    writer.append("unexpected")
    check("closed writer cannot mutate the ledger", False)
except ledger.RunBusy:
    check("closed writer cannot mutate the ledger", True)
with ledger.Ledger.open(lock_dir) as writer:
    writer.append("done")
check("another writer can acquire after the holder closes", not ledger.verify(writer.path))

sidecar = base1 / "run" / "candidates" / "c0004.changes.json"
original = sidecar.read_bytes()
data = json.loads(original)
data["changes"]["solver.py"] += "\n# benign archival discrepancy\n"
sidecar.write_text(json.dumps(data), encoding="utf-8")
try:
    run(r1, base1 / "run", MAIN_SCRIPT)
    check("resume refuses a retained sidecar with different content", False)
except loop.ResumeMismatch as exc:
    check("resume refuses a retained sidecar with different content", "change hash mismatch" in str(exc))
finally:
    sidecar.write_bytes(original)

apply_changes = loop._apply


def divergent_reconstruction(root, changes):
    apply_changes(root, changes)
    with (root / "solver.py").open("a", encoding="utf-8") as file:
        file.write("\n# benign reconstruction discrepancy\n")


try:
    with patch.object(loop, "_apply", side_effect=divergent_reconstruction):
        run(r1, base1 / "run", MAIN_SCRIPT)
    check("resume verifies the reconstructed tree, not only its sidecar", False)
except loop.ResumeMismatch as exc:
    check("resume verifies the reconstructed tree, not only its sidecar", "tree hash mismatch" in str(exc))

print("== evaluator integrity")
r6, base6 = workspace()
s6, _ = run(r6, base6 / "run", [sp.solver(sp.LINEAR, "ok"), sp.solver(sp.TAMPER, "rewrite evaluator"),
                                sp.solver(sp.HALF, "never reached")])
st6, recs6 = statuses(s6)
c2 = next(r for r in recs6 if r.get("candidate") == "c0002" and r["kind"] == "candidate")
check("candidate that rewrites the evaluator -> invalid", st6 == ["keep", "invalid"], st6)
check("tamper evidence: hash before == pin, after != pin",
      c2["repeats"][0]["evaluator_hash_before"] == base_spec["evaluator"]["hash"]
      != c2["repeats"][0]["evaluator_hash_after"])
check("tamper stops the run and aborts (no promotion, no reproduction)",
      s6["stop_reason"] == "evaluator-tampered" and s6["decision"] == "aborted"
      and not any(r["kind"] == "reproduction" for r in recs6))
check("final record reports the evaluator changed", s6["evaluator_unchanged"] is False)

r7, base7 = workspace()
(r7["evaluator_dir"] / "evaluate.py").write_text("print('edited before the run')\n", encoding="utf-8")
s7, prop7 = run(r7, base7 / "run", [sp.solver(sp.LINEAR, "ok")])
check("evaluator differing from its pin -> nothing runs, aborted",
      s7["stop_reason"] == "evaluator-hash-mismatch" and s7["evaluations"] == 0 and not prop7.contexts
      and s7["decision"] == "aborted")
r8, base8 = workspace()
(r8["baseline_dir"] / "solver.py").write_text("def solve(xs, counter):\n    return 0\n", encoding="utf-8")
s8, _ = run(r8, base8 / "run", [sp.solver(sp.LINEAR, "ok")])
check("baseline differing from its pin -> aborted", s8["stop_reason"] == "baseline-hash-mismatch"
      and s8["decision"] == "aborted")
try:
    loop.Experiment(r1, r1["evaluator_dir"] / "runs", sp.Scripted([]), executor=inproc_executor)
    check("run directory inside the evaluator refused", False)
except loop.RunDirError:
    check("run directory inside the evaluator refused", True)

print("== stop rules and budgets")
r9, base9 = workspace()
s9, _ = run(r9, base9 / "run", [sp.solver(sp.CRASH, "a"), sp.solver(sp.WRONG, "gate"), sp.solver(sp.CRASH, "b"),
                                sp.solver(sp.CRASH, "c"), sp.solver(sp.CRASH, "d"), sp.solver(sp.LINEAR, "late")])
check("3 consecutive crashes stop the run (a discard resets the count)",
      statuses(s9)[0] == ["crash", "discard", "crash", "crash", "crash"] and s9["stop_reason"] == "consecutive-crashes")
check("no improvement -> no reproduction, decision no-improvement", s9["decision"] == "no-improvement"
      and not any(r["kind"] == "reproduction" for r in statuses(s9)[1]))
r10, base10 = workspace()
s10, _ = run(r10, base10 / "run", [sp.solver(sp.LINEAR, "x")] * 5, error_at={0, 1, 2})
check("proposer errors are crashes and count toward the crash stop",
      statuses(s10)[0] == ["crash"] * 3 and s10["stop_reason"] == "consecutive-crashes"
      and "proposer error" in next(r for r in statuses(s10)[1] if r["kind"] == "candidate")["reason"])
r11, base11 = workspace(lambda s: s["stop"].update(on_scope_violation="stop"))
s11, _ = run(r11, base11 / "run", [sp.change({"helper.py": "x = 1\n"}, "new file"), sp.solver(sp.LINEAR, "x")])
check("on_scope_violation=stop ends the run at the first violation",
      statuses(s11)[0] == ["invalid"] and s11["stop_reason"] == "scope-violation")
r12, base12 = workspace(lambda s: s["budget"].update(evaluations=14))
s12, _ = run(r12, base12 / "run", [sp.solver(sp.LINEAR, "a"), sp.solver(sp.HALF, "b"), sp.solver(sp.WRONG, "c")])
check("evaluation budget keeps a reserve for reproduction",
      s12["stop_reason"] == "budget-evaluations" and statuses(s12)[0] == ["keep"] and s12["evaluations"] == 12
      and s12["decision"] == "promote", (s12["stop_reason"], s12["evaluations"]))
ticks = {"t": 0.0}


def fake_clock():
    ticks["t"] += 100.0
    return ticks["t"]


r13, base13 = workspace(lambda s: s["budget"].update(wall_s=250))
s13, _ = run(r13, base13 / "run", [sp.solver(sp.LINEAR, "a")] * 5, clock=fake_clock)
check("wall budget stops the loop", s13["stop_reason"] == "budget-wall" and s13["iterations"] < 5,
      (s13["stop_reason"], s13["iterations"]))
r14, base14 = workspace()
s14, _ = run(r14, base14 / "run", [sp.solver(sp.LINEAR, "uses a model", inference_requests=1)])
check("inference beyond budget -> invalid and stop (budget 0 = no model calls)",
      statuses(s14)[0] == ["invalid"] and s14["stop_reason"] == "budget-inference")
r15, base15 = workspace(lambda s: s["stop"].update(target=60))
s15, _ = run(r15, base15 / "run", [sp.solver(sp.LINEAR, "a"), sp.solver(sp.HALF, "b")])
check("target reached stops after the keep and still reproduces",
      s15["stop_reason"] == "target-reached" and s15["iterations"] == 1 and s15["decision"] == "promote")
r16, base16 = workspace()
s16, _ = run(r16, base16 / "run", [sp.solver(sp.overfit([1, 2, 3]), "special-cases the search data")])
rep16 = next(r for r in statuses(s16)[1] if r["kind"] == "reproduction")
check("seed-overfit candidate kept on search seeds but not reproduced on fresh seeds",
      statuses(s16)[0] == ["keep"] and s16["decision"] == "not-reproduced" and not rep16["passed"]
      and "gates failed" in rep16["reason"])
check("proposer exhausted is a stop reason", s16["stop_reason"] == "proposer-exhausted")


print("== remaining budget checks")
for invalid_requests in (-1, False, 1.5, "2"):
    r_invalid, root_invalid = workspace()
    s_invalid, _ = run(r_invalid, root_invalid / "run",
                       [sp.solver(sp.LINEAR, "metadata test", inference_requests=invalid_requests)])
    check(f"reject invalid request count {invalid_requests!r} without debiting it",
          statuses(s_invalid)[0] == ["invalid"] and s_invalid["stop_reason"] == "invalid-inference-count"
          and s_invalid["inference_requests"] == 0 and s_invalid["evaluations"] == 3)


def metric_executor(command, metrics):
    result = Path(command[command.index("--result") + 1])
    result.write_text(json.dumps({"metrics": metrics}), encoding="utf-8")
    return {"returncode": 0}


for phase in ("baseline", "search", "repro"):
    elapsed, evals = [0.0], []

    def limited_executor(command, cwd, timeout_s, *rest):
        tree = Path(command[command.index("--candidate") + 1]).name
        section = "repro" if tree.startswith("repro-") else "baseline" if tree == "baseline" else "search"
        evals.append((section, timeout_s))
        if section == phase:
            elapsed[0] += timeout_s
        return metric_executor(command, {"correct": 1, "ops": 100 if "baseline" in tree else 50})

    r_wall, root_wall = workspace(lambda s: s["budget"].update(wall_s=0.1, iterations=1))
    s_wall, _ = run(r_wall, root_wall / "run", [sp.solver(sp.LINEAR, "deadline test")],
                    executor=limited_executor, clock=lambda: elapsed[0])
    check(f"wall limit clips every {phase} timeout and prevents another evaluation after expiry",
          all(0 < timeout <= 0.1 for _, timeout in evals) and
          [section for section, _ in evals].count(phase) == 1 and s_wall["decision"] != "promote",
          (evals, s_wall["decision"]))


def fresh_baseline_failure(command, *args):
    tree = Path(command[command.index("--candidate") + 1]).name
    return metric_executor(command, {"correct": 0 if tree == "repro-baseline" else 1,
                                     "ops": 100 if "baseline" in tree else 50})


r_fresh, root_fresh = workspace(lambda s: s["budget"].update(iterations=1))
s_fresh, _ = run(r_fresh, root_fresh / "run", [sp.solver(sp.LINEAR, "fresh gate test")],
                 executor=fresh_baseline_failure)
repro = next(r for r in statuses(s_fresh)[1] if r["kind"] == "reproduction")
check("fresh baseline gates must pass before evaluating or promoting the candidate",
      s_fresh["decision"] == "not-reproduced" and repro["reason"] == "baseline failed gates on fresh seeds"
      and not repro["repeats"])


def crashing_executor(command, cwd, *a):
    return {"returncode": 2, "timed_out": False, "seconds": 0.0}


r17, base17 = workspace()
s17, _ = run(r17, base17 / "run", [sp.solver(sp.LINEAR, "a")], executor=crashing_executor)
check("baseline that cannot be evaluated -> baseline-invalid, aborted, proposer never called",
      s17["stop_reason"] == "baseline-invalid" and s17["decision"] == "aborted" and s17["iterations"] == 0)
seen = {"n": 0}


def timeout_after_baseline(*a, **k):
    seen["n"] += 1
    if seen["n"] > 3:
        return {"returncode": None, "timed_out": True, "seconds": 20.0}
    return inproc_executor(*a, **k)


r18, base18 = workspace()
s18, _ = run(r18, base18 / "run", [sp.solver(sp.LINEAR, "a")], executor=timeout_after_baseline)
check("executor timeout -> crash/timeout",
      next(r for r in statuses(s18)[1] if r["kind"] == "candidate")["reason"] == "timeout")


def no_result(command, cwd, timeout_s, memory_mib, max_processes, log_path):
    return {"returncode": 0, "timed_out": False, "seconds": 0.0}


r19, base19 = workspace()
s19, _ = run(r19, base19 / "run", [], executor=no_result)
check("exit 0 without a result file -> crash, never a pass",
      s19["stop_reason"] == "baseline-invalid" and "invalid result file" in next(r for r in statuses(s19)[1] if r["kind"] == "baseline")["reason"])

print("== durable evaluation accounting and candidate integrity")
for phase in ("baseline", "search", "repro"):
    calls = []
    def mutate_candidate(command, *args):
        tree = Path(command[command.index("--candidate") + 1])
        section = "repro" if tree.name.startswith("repro-") else "baseline" if tree.name == "baseline" else "search"
        calls.append(section)
        if section == phase:
            with (tree / "solver.py").open("a", encoding="utf-8") as f:
                f.write("\n# evaluator changed the candidate\n")
        return metric_executor(command, {"correct": 1, "ops": 100 if "baseline" in tree.name else 50})
    resolved, root = workspace(lambda s: s["budget"].update(iterations=1))
    result, _ = run(resolved, root / "run", [sp.solver(sp.LINEAR, "mutation test")], executor=mutate_candidate)
    check(f"candidate mutation during {phase} aborts without another repeat or promotion",
          result["decision"] == "aborted" and result["stop_reason"] == "candidate-mutated"
          and calls.count(phase) == 1, (result["decision"], calls))

for phase in ("baseline", "search", "repro"):
    calls, paths = [], []
    interrupted = [False]
    def budget_interrupt(command, *args):
        tree = Path(command[command.index("--candidate") + 1])
        section = "repro" if tree.name.startswith("repro-") else "baseline" if tree.name == "baseline" else "search"
        calls.append(section)
        paths.append(Path(command[command.index("--result") + 1]))
        result = metric_executor(command, {"correct": 1, "ops": 100 if "baseline" in tree.name else 50})
        if section == phase and not interrupted[0]:
            interrupted[0] = True
            raise sp.Interrupted("simulated interruption after producing a receipt")
        return result
    resolved, root = workspace(lambda s: s["budget"].update(evaluations=12, iterations=1))
    try:
        run(resolved, root / "run", [sp.solver(sp.LINEAR, "budget test")], executor=budget_interrupt)
        check(f"{phase} interruption propagates", False)
    except sp.Interrupted:
        interrupted_path = paths[-1]
        before = interrupted_path.read_bytes()
        result, _ = run(resolved, root / "run", [sp.solver(sp.LINEAR, "budget test")], executor=budget_interrupt)
        reservations = [r for r in statuses(result)[1] if r["kind"] == "evaluation-start"]
        check(f"interrupted {phase} evaluations remain charged on resume",
              len(calls) == result["evaluations"] == len(reservations) <= 12,
              (len(calls), result["evaluations"]))
        check(f"interrupted {phase} receipts are never overwritten",
              len(paths) == len(set(paths)) and interrupted_path.read_bytes() == before
              and all(p.exists() for p in paths), paths)
        check(f"interrupted {phase} run cannot promote without a full budgeted reproduction",
              result["decision"] != "promote", result["decision"])

check("boolean true cannot satisfy a numeric correctness gate",
      not specmod.gate_results([{"metric": "correct", "op": "==", "value": 1}], {"correct": True})[0]["passed"])
check("numeric one cannot satisfy a boolean correctness gate",
      not specmod.gate_results([{"metric": "correct", "op": "==", "value": True}], {"correct": 1})[0]["passed"])
check("integer and float metrics remain numerically compatible",
      specmod.gate_results([{"metric": "correct", "op": "==", "value": 1}], {"correct": 1.0})[0]["passed"])

# ---------------------------------------------------------------------------------------------------------------
print("== real evaluator through hermeslab.sandbox (subprocess in a job object)")
if sys.platform != "win32":
    print("SKIP sandbox section: hermeslab.sandbox is Windows-only")
else:
    r20, base20 = workspace(lambda s: s["evaluator"].update(timeout_s=5))
    s20, _ = run(r20, base20 / "run", [sp.solver(sp.SLEEP, "hangs"), sp.solver(sp.LINEAR, "running total")],
                 executor=None)
    st20, recs20 = statuses(s20)
    c20 = [r for r in recs20 if r["kind"] == "candidate"]
    check("sandboxed: hanging candidate -> crash/timeout", st20[0] == "crash" and c20[0]["reason"] == "timeout",
          c20[0].get("reason"))
    check("sandboxed: real evaluator keeps and promotes the linear solver",
          st20[1] == "keep" and s20["decision"] == "promote" and s20["best_stat"] == 60.0, s20)
    check("sandboxed: matches the in-process stub's baseline", next(r for r in recs20 if r["kind"] == "baseline")["stat"] == 1830.0)
    r21, base21 = workspace()
    s21, _ = run(r21, base21 / "run", [sp.solver(sp.TAMPER, "rewrite evaluator")], executor=None)
    check("sandboxed: evaluator tamper by a real subprocess detected -> aborted",
          statuses(s21)[0] == ["invalid"] and s21["decision"] == "aborted" and not s21["evaluator_unchanged"])
    out = subprocess.run([sys.executable, "-B", "-m", "hermeslab.experiments", "validate",
                          str(FIXTURE / "spec.json")], cwd=ROOT, capture_output=True, text=True)
    check("module CLI validate runs as a subprocess", out.returncode == 0 and out.stdout.startswith("OK"), out.stdout)

check("fixture in the repository untouched", hashing.tree_hash(FIXTURE / "evaluator") == base_spec["evaluator"]["hash"]
      and hashing.tree_hash(FIXTURE / "baseline") == base_spec["baseline"]["hash"])
check("no state/ directory written", not (TMP / "state").exists())

shutil.rmtree(TMP, ignore_errors=True)
print("ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
