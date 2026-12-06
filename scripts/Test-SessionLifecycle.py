"""Offline tests for scripts/Analyze-SessionLifecycle.py (synthetic receipts only; no engine)."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("lifecycle", ROOT / "scripts" / "Analyze-SessionLifecycle.py")
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)

passed, failed = 0, []


def check(note, cond):
    global passed
    if cond:
        passed += 1
    else:
        failed.append(note)


T0 = "2026-12-06T10:00:00+00:00"


def utc(seconds):
    import datetime
    return (datetime.datetime.fromisoformat(T0) + datetime.timedelta(seconds=seconds)).isoformat()


def sample(t, read, stage="serve", **kw):
    return {"time": 1000.0 + t, "utc": utc(t), "stage": stage, "engine_read_mib_s": read, **kw}


def receipt(ready=30, ended=200, reason="stop requested"):
    return {"started": utc(0), "ready_at": utc(ready), "ended": utc(ended), "reason": reason,
            "model": "m", "cleanup_ok": True}


# busy 40-60 (5 s samples), quiet 60-130, busy 130-140, quiet until the last sample at 195; end at 200
samples = [sample(t, 0.0, stage="launch") for t in range(0, 30, 5)]
for t in range(30, 200, 5):
    busy = 40 <= t < 60 or 130 <= t < 140
    samples.append(sample(t, 100.0 if busy else 1.0, engine_wset_gib=2.0, engine_gpu_dedicated_gib=4.0))
r = lc.analyze(receipt(), samples)
check("startup is started -> ready", r["startup_s"] == 30.0)
check("serve is ready -> ended", r["serve_s"] == 170.0)
check("busy time counts busy sample steps", r["busy_s"] == 30.0)
check("busy fraction", r["busy_fraction"] == round(30 / 170, 3))
check("one gap between busy periods (55 -> 130)", r["gaps_s"] == [75.0])
check("idle tail from last busy sample to end", r["idle_tail_s"] == 65.0)
check("shutdown from last sample to end", r["shutdown_s"] == 5.0)
check("memory means over serve samples", r["mean_engine_wset_gib"] == 2.0 and r["mean_engine_gpu_dedicated_gib"] == 4.0)
check("sample count", r["samples"] == len(samples))

# the threshold is inclusive and launch-stage reads never count as busy
r = lc.analyze(receipt(), [sample(0, 500.0, stage="launch"), sample(30, 32.0), sample(35, 31.9)])
check("threshold inclusive, launch excluded", r["busy_s"] == 5.0 and r["gaps_s"] == [])

# a telemetry hole longer than max_sample_s is neither busy time nor a busy-to-busy step
r = lc.analyze(receipt(), [sample(30, 100.0), sample(70, 100.0), sample(75, 100.0)])
check("long sample interval not counted as busy", r["busy_s"] == 5.0)
check("busy samples separated by a hole are a gap", r["gaps_s"] == [40.0])

# no busy samples: no tail, no gaps, zero busy fraction
r = lc.analyze(receipt(), [sample(30, 0.0), sample(35, 0.0)])
check("never busy", r["idle_tail_s"] is None and r["gaps_s"] == [] and r["busy_fraction"] == 0.0)

# missing ready/end and no samples do not raise
r = lc.analyze({"started": utc(0)}, [])
check("incomplete receipt tolerated", r["startup_s"] is None and r["serve_s"] is None and r["busy_fraction"] is None
      and r["shutdown_s"] is None)

# what-if
rows = [{"gaps_s": [75.0, 250.0], "idle_tail_s": 400.0, "reason": "idle for 3.0 min"},
        {"gaps_s": [30.0], "idle_tail_s": 600.0, "reason": "stop requested"},
        {"gaps_s": [], "idle_tail_s": None, "reason": "idle for 3.0 min"}]
w = {x["timeout_min"]: x for x in lc.whatif(rows, (1, 5, 10))}
check("what-if gaps longer than 1 min", w[1]["gaps_longer"] == 2)
check("what-if gaps longer than 5 min", w[5]["gaps_longer"] == 0)
check("what-if held minutes capped by the timeout", w[1]["idle_stop_minutes_held"] == 1.0)
check("what-if held minutes capped by the tail", w[10]["idle_stop_minutes_held"] == round(400 / 60, 1))
check("only idle-stopped sessions count as held", w[5]["idle_stop_minutes_held"] == 5.0)
s = lc.summary([dict(x, startup_s=10.0, shutdown_s=3.0, busy_fraction=0.5) for x in rows])
check("summary counts", s["sessions"] == 3 and s["gaps"] == 3 and s["idle_stopped"] == 2
      and s["longest_gaps_s"] == [250.0, 75.0, 30.0])

# load: torn line, samples without time/utc, missing telemetry, missing receipt
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    a = td / "20261206-100000-m"
    a.mkdir()
    (a / "receipt.json").write_text(json.dumps(receipt()), encoding="utf-8")
    (a / "telemetry.jsonl").write_text(json.dumps(sample(30, 100.0)) + "\n" + json.dumps({"stage": "serve"}) + "\n"
                                       + json.dumps(sample(35, 1.0)) + "\n{\"time\": 10", encoding="utf-8")
    got = lc.load(a)
    check("torn final line and incomplete samples skipped", got is not None and len(got[1]) == 2)
    b = td / "20261206-110000-m"
    b.mkdir()
    (b / "receipt.json").write_text(json.dumps(receipt()), encoding="utf-8")
    check("missing telemetry gives no samples", lc.load(b)[1] == [])
    c = td / "20261205-090000-m"
    c.mkdir()
    check("missing receipt skipped", lc.load(c) is None)
    out = td / "out.json"
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = lc.main(["--sessions", str(td), "--since", "20261206", "--json", str(out)])
    data = json.loads(out.read_text(encoding="utf-8"))
    check("main writes json and filters by --since", code == 0 and [r["session"] for r in data["rows"]]
          == ["20261206-100000-m", "20261206-110000-m"] and "what-if" in buf.getvalue())
    check("main never writes into the session directories",
          sorted(p.name for p in a.iterdir()) == ["receipt.json", "telemetry.jsonl"])

for note in failed:
    print("FAIL", note)
print(f"{passed}/{passed + len(failed)} lifecycle checks passed")
sys.exit(1 if failed else 0)
