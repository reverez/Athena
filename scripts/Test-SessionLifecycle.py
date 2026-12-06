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
check("observed is the sum of sampled intervals (30 -> 195)", r["observed_s"] == 165.0)
check("busy time counts busy intervals", r["busy_s"] == 30.0 and r["quiet_s"] == 135.0)
check("unknown is the unsampled edge (195 -> 200)", r["unknown_s"] == 5.0)
check("coverage is observed / serve", r["coverage"] == round(165 / 170, 3))
check("busy fraction is of observed time", r["busy_fraction"] == round(30 / 165, 3))
check("gap runs from the end of one busy interval (60) to the next (130)", r["gaps_s"] == [70.0])
check("no uncertain gaps when fully observed", r["uncertain_gaps"] == [])
check("idle tail from the end of the last busy interval to the last sample", r["idle_tail_s"] == 55.0
      and r["idle_tail_unknown_s"] == 0.0)
check("end after last sample", r["end_after_last_sample_s"] == 5.0)
check("shutdown reported when cleanup is verified", r["shutdown_s"] == 5.0)
check("memory means over serve samples", r["mean_engine_wset_gib"] == 2.0 and r["mean_engine_gpu_dedicated_gib"] == 4.0)
check("sample count and no errors", r["samples"] == len(samples) and r["telemetry_error"] is None
      and r["receipt_error"] is None)

# a short observed quiet gap is a gap (no minimum length)
r = lc.analyze(receipt(), [sample(30, 100.0), sample(35, 1.0), sample(40, 100.0), sample(45, 1.0)])
check("a 5 s observed quiet gap counts", r["gaps_s"] == [5.0])

# the threshold is inclusive and launch-stage reads never count as busy
r = lc.analyze(receipt(), [sample(0, 500.0, stage="launch"), sample(30, 32.0), sample(35, 31.9)])
check("threshold inclusive, launch excluded", r["busy_s"] == 5.0 and r["gaps_s"] == [])

# negative control: a telemetry hole is unknown time and makes the gap uncertain, never an observed gap
r = lc.analyze(receipt(), [sample(30, 100.0), sample(35, 1.0), sample(75, 1.0), sample(80, 100.0), sample(85, 1.0)])
check("hole is unknown, not busy or quiet", r["busy_s"] == 10.0 and r["quiet_s"] == 5.0 and r["observed_s"] == 15.0)
check("gap across a hole is uncertain", r["gaps_s"] == [] and r["uncertain_gaps"] == [{"gap_s": 45.0, "unknown_s": 40.0}])
check("coverage reflects the hole", r["coverage"] == round(15 / 170, 3))

# negative control: no telemetry at all is unknown, never zero activity
r = lc.analyze(receipt(), [])
check("no telemetry: busy fraction unknown, coverage zero, all unknown",
      r["busy_fraction"] is None and r["coverage"] == 0.0 and r["unknown_s"] == 170.0 and r["idle_tail_s"] is None)
check("no telemetry: no shutdown time", r["end_after_last_sample_s"] is None and r["shutdown_s"] is None)

# negative control: samples without a read rate are unknown
r = lc.analyze(receipt(), [sample(30, None), sample(35, None), sample(40, None)])
check("missing read rates are unknown", r["observed_s"] == 0.0 and r["busy_fraction"] is None)

# observed and never busy: zero busy fraction is supported, but no tail
r = lc.analyze(receipt(), [sample(30, 0.0), sample(35, 0.0)])
check("observed quiet only", r["busy_fraction"] == 0.0 and r["idle_tail_s"] is None and r["gaps_s"] == [])

# negative control: an idle tail across a hole is reported with its unknown part
r = lc.analyze(receipt(), [sample(30, 100.0), sample(35, 1.0), sample(90, 1.0)])
check("tail with unknown part", r["idle_tail_s"] == 55.0 and r["idle_tail_unknown_s"] == 55.0)

# negative control: failed cleanup gives no shutdown time
r = lc.analyze(dict(receipt(), cleanup_ok=False), [sample(30, 1.0), sample(35, 1.0)])
check("unverified cleanup: shutdown None, raw end time kept", r["shutdown_s"] is None
      and r["end_after_last_sample_s"] == 165.0 and r["cleanup_ok"] is False)
r = lc.analyze({k: v for k, v in receipt().items() if k != "cleanup_ok"}, [sample(30, 1.0)])
check("missing cleanup flag: shutdown None", r["shutdown_s"] is None)

# negative control: out-of-order or duplicate sample times
r = lc.analyze(receipt(), [sample(30, 100.0), sample(40, 1.0), sample(35, 100.0)])
check("out-of-order samples: error and all unknown", r["telemetry_error"] and r["observed_s"] == 0.0
      and r["busy_fraction"] is None and r["gaps_s"] == [] and r["end_after_last_sample_s"] is None)
r = lc.analyze(receipt(), [sample(30, 100.0), sample(30, 1.0)])
check("duplicate sample times are an error", r["telemetry_error"] is not None)

# negative control: a sample after the receipt end
r = lc.analyze(receipt(ended=100), [sample(30, 1.0), sample(150, 1.0)])
check("sample after end is an error", r["telemetry_error"] == "sample after receipt end" and r["shutdown_s"] is None)

# negative control: receipt times out of order
r = lc.analyze(receipt(ready=30, ended=10), [])
check("end before ready", r["receipt_error"] == "end before ready" and r["serve_s"] is None and r["coverage"] is None)
r = lc.analyze(dict(receipt(), started=utc(50)), [])
check("ready before start", r["receipt_error"] == "ready before start" and r["startup_s"] is None)
r = lc.analyze({"started": "not a time", "ready_at": utc(30)}, [])
check("malformed and missing receipt times tolerated", r["startup_s"] is None and r["serve_s"] is None
      and r["busy_fraction"] is None and r["shutdown_s"] is None)

# negative controls (second review): invalid telemetry contributes nothing and stays in bounds
r = lc.analyze(receipt(ready=30, ended=40), [sample(t, 100.0) for t in (30, 35, 40, 45, 50)])
check("reviewer example: samples past the end are refused, not counted",
      r["telemetry_error"] == "sample after receipt end" and r["observed_s"] == 0.0 and r["busy_s"] == 0.0
      and r["unknown_s"] == 10.0 and r["coverage"] == 0.0 and r["busy_fraction"] is None and r["gaps_s"] == [])
r = lc.analyze(receipt(ready=30), [sample(20, 100.0), sample(25, 1.0), sample(30, 100.0), sample(35, 1.0)])
check("a serve sample before ready is refused", r["telemetry_error"] == "serve sample before ready"
      and r["observed_s"] == 0.0 and r["gaps_s"] == [])
r = lc.analyze(receipt(), [sample(20, 0.0, stage="launch"), sample(30, 1.0), sample(35, 1.0)])
check("launch samples before ready are fine", r["telemetry_error"] is None and r["observed_s"] == 5.0)
r = lc.analyze(receipt(), [sample(30, float("nan")), sample(35, 1.0)])
check("a NaN read rate is refused", r["telemetry_error"] == "non-finite or non-numeric read rate" and r["observed_s"] == 0.0)
r = lc.analyze(receipt(), [sample(30, float("inf")), sample(35, 1.0)])
check("an infinite read rate is refused", r["telemetry_error"] is not None and r["busy_fraction"] is None)
r = lc.analyze(receipt(), [sample(30, "fast"), sample(35, 1.0)])
check("a non-numeric read rate is refused", r["telemetry_error"] is not None)
r = lc.analyze(receipt(), [dict(sample(30, 1.0), time=float("nan")), sample(35, 1.0)])
check("a NaN sample time is refused", r["telemetry_error"] == "non-finite sample time" and r["observed_s"] == 0.0)
naive = dict(sample(35, 1.0), utc="2026-12-06T10:00:35")
r = lc.analyze(receipt(), [sample(30, 1.0), naive])
check("a naive sample utc is refused, not compared", r["telemetry_error"] == "sample utc missing or not timezone-aware")
r = lc.analyze(dict(receipt(), ended="2026-12-06T10:03:20"), [sample(30, 1.0), sample(35, 1.0)])
check("a naive receipt time gives no window and no telemetry statistics", r["serve_s"] is None
      and r["telemetry_error"] == "no valid serve window" and r["observed_s"] == 0.0)
r = lc.analyze(receipt(ready=30, ended=35), [sample(30, 100.0), dict(sample(32, 1.0), time=1040.0)])
check("observed time beyond the serve window is refused",
      r["telemetry_error"] == "observed time exceeds the serve window" and r["observed_s"] == 0.0 and r["unknown_s"] == 5.0)
bad = lc.analyze(receipt(ready=30, ended=40), [sample(t, 100.0 if t != 45 else 1.0) for t in (30, 35, 45, 400)])
good = lc.analyze(receipt(), [sample(30, 100.0), sample(35, 1.0), sample(130, 1.0), sample(135, 100.0),
                               sample(140, 1.0)])
check("an invalid row keeps its own fields bounded", bad["unknown_s"] >= 0 and bad["coverage"] <= 1.0)
mix = [dict(good, reason="idle for 3.0 min"), dict(bad, gaps_s=[999.0], reason="idle for 3.0 min", idle_tail_s=999.0,
                                                     idle_tail_unknown_s=0.0)]
s2 = lc.summary(mix)
w2 = lc.whatif(mix, (1,))[0]
check("invalid rows are left out of the summary and counted", s2["sessions"] == 2 and s2["valid_sessions"] == 1
      and s2["telemetry_errors"] == 1 and 999.0 not in s2["longest_gaps_s"])
check("invalid rows are left out of the what-if and counted", w2["invalid_sessions_excluded"] == 1
      and w2["gaps_longer"] == 0 and w2["uncertain_gaps_longer"] == 1)

# what-if
def row(gaps, tail, reason, tail_unknown=0.0, uncertain=()):
    return {"gaps_s": gaps, "idle_tail_s": tail, "idle_tail_unknown_s": None if tail is None else tail_unknown,
            "reason": reason, "uncertain_gaps": [{"gap_s": g, "unknown_s": 1.0} for g in uncertain]}


rows = [row([75.0, 250.0], 400.0, "idle for 3.0 min", uncertain=(90.0,)),
        row([30.0], 600.0, "stop requested"),
        row([], None, "idle for 3.0 min"),
        row([], 500.0, "idle for 3.0 min", tail_unknown=20.0)]
w = {x["timeout_min"]: x for x in lc.whatif(rows, (1, 5, 10))}
check("what-if observed gaps longer than 1 min", w[1]["gaps_longer"] == 2)
check("what-if uncertain gaps are counted separately", w[1]["uncertain_gaps_longer"] == 1 and w[5]["uncertain_gaps_longer"] == 0)
check("what-if observed gaps longer than 5 min", w[5]["gaps_longer"] == 0)
check("what-if held minutes capped by the timeout", w[1]["idle_stop_minutes_held"] == 1.0)
check("what-if held minutes capped by the tail", w[10]["idle_stop_minutes_held"] == round(400 / 60, 1))
check("held minutes use only supported idle-stopped sessions and say so",
      w[5]["idle_stop_minutes_held"] == 5.0 and w[5]["held_sessions_used"] == 1 and w[5]["held_sessions_excluded"] == 2)
s = lc.summary([dict(x, startup_s=10.0, shutdown_s=3.0 if i else None, busy_fraction=0.5, coverage=0.9,
                     observed_s=1.0 if i else 0.0) for i, x in enumerate(rows)])
check("summary counts", s["sessions"] == 4 and s["gaps"] == 3 and s["idle_stopped"] == 3
      and s["longest_gaps_s"] == [250.0, 75.0, 30.0] and s["uncertain_gaps"] == 1)
check("summary shutdown only from verified rows", s["shutdown_verified_sessions"] == 3
      and s["sessions_with_observations"] == 3)

# load: torn line, samples without time/utc, missing telemetry, missing receipt
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    a = td / "20261206-100000-m"
    a.mkdir()
    (a / "receipt.json").write_text(json.dumps(receipt()), encoding="utf-8")
    (a / "telemetry.jsonl").write_text(json.dumps(sample(30, 100.0)) + "\n" + json.dumps({"stage": "serve"}) + "\n"
                                       + json.dumps(sample(35, 1.0)) + "\n{\"time\": 10", encoding="utf-8")
    got = lc.load(a)
    check("torn final line and incomplete samples dropped and counted", got is not None and len(got[1]) == 2
          and got[2] == 2)
    b = td / "20261206-110000-m"
    b.mkdir()
    (b / "receipt.json").write_text(json.dumps(receipt()), encoding="utf-8")
    check("missing telemetry gives no samples", lc.load(b)[1:] == ([], 0))
    (b / "telemetry.jsonl").write_text("[1, 2]\n" + json.dumps({"time": True, "utc": utc(1)}) + "\n"
                                       + json.dumps({"time": 1.0, "utc": "yesterday"}) + "\n", encoding="utf-8")
    check("malformed records (not an object, boolean time, bad utc) dropped", lc.load(b)[1:] == ([], 3))
    c = td / "20261205-090000-m"
    c.mkdir()
    check("missing receipt skipped", lc.load(c) is None)
    (c / "receipt.json").write_text("[]", encoding="utf-8")
    check("a receipt that is not an object is skipped", lc.load(c) is None)
    out = td / "out.json"
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = lc.main(["--sessions", str(td), "--since", "20261206", "--json", str(out)])
    data = json.loads(out.read_text(encoding="utf-8"))
    check("main writes json and filters by --since", code == 0 and [r["session"] for r in data["rows"]]
          == ["20261206-100000-m", "20261206-110000-m"] and "what-if" in buf.getvalue()
          and data["rows"][0]["dropped_records"] == 2 and data["summary"]["dropped_records"] == 5)
    check("main never writes into the session directories",
          sorted(p.name for p in a.iterdir()) == ["receipt.json", "telemetry.jsonl"])

for note in failed:
    print("FAIL", note)
print(f"{passed}/{passed + len(failed)} lifecycle checks passed")
sys.exit(1 if failed else 0)
