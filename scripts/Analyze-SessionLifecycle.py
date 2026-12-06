"""Read-only lifecycle analysis of supervised inference sessions (roadmap M2: startup, work, idle, shutdown).

For each session receipt in state/sessions/<id>/ (receipt.json + telemetry.jsonl) it reports:

- startup: daemon start -> engine ready (receipt times);
- serve: engine ready -> receipt end, split into three kinds of time. Each interval between two consecutive
  serve-stage samples of at most MAX_SAMPLE_S is *observed*: busy when the first sample's owned-engine reads
  are at or above the daemon's engine-busy threshold (hermeslab.activity.ENGINE_BUSY_READ_MIB_S, 32 MiB/s),
  otherwise quiet. Everything else in the serve window is *unknown*: a longer interval (a telemetry hole), an
  interval whose first sample has no read rate, and the edges before the first and after the last sample.
  coverage = observed / serve. The busy fraction is busy / observed, and None when nothing was observed:
  missing telemetry is never reported as inactivity;
- gaps: each maximal run of non-busy intervals between two busy intervals, from the end of one busy interval
  to the start of the next. A gap made only of observed quiet intervals is an *observed gap* (any length);
  a gap containing unknown time is an *uncertain gap*, reported with its unknown seconds;
- idle tail: from the end of the last busy interval to the last serve sample, with its unknown part;
- end_after_last_sample_s: last telemetry sample -> receipt end (up to one sample interval, engine stop and
  cleanup). shutdown_s repeats it only when the receipt records cleanup_ok true; otherwise it is None;
- memory held: mean owned-engine working set and dedicated GPU memory over serve samples.

Telemetry is validated before any time is counted: sample times must be finite and increase strictly,
UTC stamps must be timezone-aware, read rates finite, serve samples inside [ready, end] and no sample after
the end. Otherwise the session's serve time is all unknown, telemetry_error says why, and the row is left
out of the summary and the what-if (which count what they excluded). observed never exceeds serve and
unknown is never negative. Receipt times out of order (ready before start, end before ready) give no
durations and a receipt_error.

A what-if table counts, for candidate idle timeouts, observed gaps longer than the timeout (each would have
unloaded a session that was still in use and costs a relaunch), uncertain gaps longer than it (might have),
and the idle minutes that idle-stopped sessions would have held. Held minutes use only idle-stopped sessions
with a busy interval and a fully observed idle tail; the table states how many it used and excluded. It is a
counterfactual from engine reads only: client work that reads nothing from the engine (an agent's tool run,
a person typing) appears as a gap, so the counts are an upper bound on what the engine signal alone would
interrupt, not a prediction of user impact. It never changes a timeout.
Never starts, stops or touches an engine; reads local receipts only.

    python -B scripts/Analyze-SessionLifecycle.py [--sessions state/sessions] [--since 20261206] [--json out.json]
"""
import argparse
import datetime
import json
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
BUSY_MIB_S = 32.0          # hermeslab.activity.ENGINE_BUSY_READ_MIB_S
MAX_SAMPLE_S = 10.0        # a longer interval between samples is unknown time, neither busy nor quiet
TIMEOUTS_MIN = (1, 3, 5, 10, 20)


def _utc(text):
    """A timezone-aware datetime, or None for anything else (naive times cannot be compared safely)."""
    try:
        t = datetime.datetime.fromisoformat(text) if isinstance(text, str) and text else None
    except ValueError:
        return None
    return t if t is not None and t.utcoffset() is not None else None


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _seconds(a, b):
    return None if a is None or b is None else round((b - a).total_seconds(), 1)


def _rate(sample):
    value = sample.get("engine_read_mib_s")
    return value if _finite(value) else None


def analyze(receipt, samples, busy_mib_s=BUSY_MIB_S, max_sample_s=MAX_SAMPLE_S):
    """Pure. receipt: the session receipt dict; samples: telemetry dicts in file order. Returns metrics."""
    started, ready, ended = _utc(receipt.get("started")), _utc(receipt.get("ready_at")), _utc(receipt.get("ended"))
    receipt_error = None
    if started and ready and ready < started:
        receipt_error, started = "ready before start", None
    if ready and ended and ended < ready:
        receipt_error, ready, ended = "end before ready", None, None
    serve = [s for s in samples if s.get("stage") == "serve"]
    times = [s["time"] for s in samples]
    telemetry_error = None
    if ready is None or ended is None:
        telemetry_error = "no valid serve window" if serve else None
    elif any(not _finite(t) for t in times):
        telemetry_error = "non-finite sample time"
    elif any(_utc(x.get("utc")) is None for x in samples):
        telemetry_error = "sample utc missing or not timezone-aware"
    elif any(b <= a for a, b in zip(times, times[1:])):
        telemetry_error = "sample times do not increase"
    elif any(x.get("engine_read_mib_s") is not None and _rate(x) is None for x in serve):
        telemetry_error = "non-finite or non-numeric read rate"
    elif any(_utc(x["utc"]) < ready for x in serve):
        telemetry_error = "serve sample before ready"
    elif any(_utc(x["utc"]) > ended for x in samples):
        telemetry_error = "sample after receipt end"
    # classify each interval between consecutive serve samples: (kind, seconds), kind in B (busy), Q (quiet), U
    intervals = []
    if telemetry_error is None:
        for cur, nxt in zip(serve, serve[1:]):
            step = nxt["time"] - cur["time"]
            rate = _rate(cur)
            if step > max_sample_s or rate is None:
                intervals.append(("U", step))
            else:
                intervals.append(("B" if rate >= busy_mib_s else "Q", step))
    busy_s = sum(s for k, s in intervals if k == "B")
    observed_s = sum(s for k, s in intervals if k != "U")
    gaps, uncertain, run, seen_busy = [], [], [], False
    for kind, step in intervals:
        if kind == "B":
            if seen_busy and run:
                unknown = sum(s for k, s in run if k == "U")
                total = round(sum(s for _, s in run), 1)
                if unknown:
                    uncertain.append({"gap_s": total, "unknown_s": round(unknown, 1)})
                else:
                    gaps.append(total)
            seen_busy, run = True, []
        else:
            run.append((kind, step))
    tail = tail_unknown = None
    if seen_busy:
        tail = round(sum(s for _, s in run), 1)
        tail_unknown = round(sum(s for k, s in run if k == "U"), 1)
    serve_s = _seconds(ready, ended)
    if telemetry_error is None and serve_s is not None and observed_s > serve_s + 0.05:
        telemetry_error = "observed time exceeds the serve window"
    if telemetry_error is not None:  # invalid telemetry contributes nothing
        intervals, busy_s, observed_s, gaps, uncertain, tail, tail_unknown = [], 0.0, 0.0, [], [], None, None
    last_sample = _utc(samples[-1]["utc"]) if samples and telemetry_error is None else None
    end_after = _seconds(last_sample, ended)
    observed_s = min(observed_s, serve_s) if serve_s is not None else observed_s
    covered = round(observed_s / serve_s, 3) if serve_s else None

    def mean(key):
        values = [s[key] for s in serve if isinstance(s.get(key), (int, float))]
        return round(statistics.fmean(values), 2) if values else None

    return {
        "model": receipt.get("model"), "reason": receipt.get("reason"),
        "started": receipt.get("started"),
        "startup_s": _seconds(started, ready), "serve_s": serve_s,
        "observed_s": round(observed_s, 1), "busy_s": round(busy_s, 1),
        "quiet_s": round(observed_s - busy_s, 1),
        "unknown_s": round(max(serve_s - observed_s, 0.0), 1) if serve_s is not None else None,
        "coverage": covered,
        "busy_fraction": round(busy_s / observed_s, 3) if observed_s else None,
        "gaps_s": gaps, "uncertain_gaps": uncertain,
        "idle_tail_s": tail, "idle_tail_unknown_s": tail_unknown,
        "end_after_last_sample_s": end_after,
        "shutdown_s": end_after if receipt.get("cleanup_ok") is True else None,
        "mean_engine_wset_gib": mean("engine_wset_gib"), "mean_engine_gpu_dedicated_gib": mean("engine_gpu_dedicated_gib"),
        "cleanup_ok": receipt.get("cleanup_ok"), "samples": len(samples),
        "telemetry_error": telemetry_error, "receipt_error": receipt_error,
    }


def idle_stop(row):
    return str(row.get("reason") or "").startswith("idle for")


def held_basis(row):
    """True when an idle-stopped session's idle tail is fully observed and follows a busy interval."""
    return idle_stop(row) and row.get("idle_tail_s") is not None and row.get("idle_tail_unknown_s") == 0


def valid(row):
    """Rows whose telemetry and receipt passed validation; only these feed telemetry statistics."""
    return not row.get("telemetry_error") and not row.get("receipt_error")


def whatif(rows, timeouts_min=TIMEOUTS_MIN):
    """Pure. Per timeout: observed and uncertain gaps longer than it; idle minutes held (supported sessions only).

    Rows with a telemetry or receipt error are excluded and counted."""
    invalid = sum(1 for r in rows if not valid(r))
    rows = [r for r in rows if valid(r)]
    used = [r for r in rows if held_basis(r)]
    excluded = sum(1 for r in rows if idle_stop(r)) - len(used)
    out = []
    for minutes in timeouts_min:
        limit = minutes * 60
        out.append({
            "timeout_min": minutes,
            "gaps_longer": sum(1 for r in rows for g in r["gaps_s"] if g > limit),
            "uncertain_gaps_longer": sum(1 for r in rows for g in r.get("uncertain_gaps", []) if g["gap_s"] > limit),
            "idle_stop_minutes_held": round(sum(min(r["idle_tail_s"], limit) for r in used) / 60, 1),
            "held_sessions_used": len(used), "held_sessions_excluded": excluded, "invalid_sessions_excluded": invalid,
        })
    return out


def summary(rows):
    def med(key, subset=None):
        values = [r[key] for r in (rows if subset is None else subset) if r.get(key) is not None]
        return round(statistics.median(values), 3 if key in ("coverage", "busy_fraction") else 1) if values else None

    every, rows = rows, [r for r in rows if valid(r)]
    gaps = sorted(g for r in rows for g in r["gaps_s"])
    return {"sessions": len(every), "valid_sessions": len(rows),
            "sessions_with_observations": sum(1 for r in rows if r.get("observed_s")),
            "median_coverage": med("coverage"),
            "median_startup_s": med("startup_s"),
            "median_shutdown_s": med("shutdown_s"),
            "shutdown_verified_sessions": sum(1 for r in rows if r.get("shutdown_s") is not None),
            "median_busy_fraction_observed": med("busy_fraction"),
            "gaps": len(gaps), "longest_gaps_s": gaps[-5:][::-1],
            "uncertain_gaps": sum(len(r.get("uncertain_gaps", [])) for r in rows),
            "idle_stopped": sum(1 for r in rows if idle_stop(r)),
            "telemetry_errors": sum(1 for r in every if r.get("telemetry_error")),
            "receipt_errors": sum(1 for r in every if r.get("receipt_error")),
            "dropped_records": sum(r.get("dropped_records", 0) for r in every)}


def load(session_dir):
    """(receipt, samples, dropped) or None when the session has no readable receipt.

    dropped counts telemetry lines that are not JSON objects with a numeric time and a utc string."""
    try:
        receipt = json.loads((session_dir / "receipt.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    if not isinstance(receipt, dict):
        return None
    samples, dropped = [], 0
    try:
        with (session_dir / "telemetry.jsonl").open(encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    s = json.loads(line)
                except ValueError:
                    dropped += 1  # e.g. a torn final line from an interrupted writer
                    continue
                if isinstance(s, dict) and _finite(s.get("time")) and _utc(s.get("utc")) is not None:
                    samples.append(s)
                else:
                    dropped += 1
    except FileNotFoundError:
        pass
    return receipt, samples, dropped


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", type=Path, default=ROOT / "state" / "sessions")
    ap.add_argument("--since", default="", help="only session ids >= this prefix, e.g. 20261206")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    rows = []
    for d in sorted(p for p in a.sessions.glob("*") if p.is_dir() and p.name >= a.since):
        loaded = load(d)
        if loaded is None:
            continue
        receipt, samples, dropped = loaded
        row = analyze(receipt, samples)
        row["session"], row["dropped_records"] = d.name, dropped
        rows.append(row)

    def cell(v, fmt="{}"):
        return "-" if v is None else fmt.format(v)

    print(f"{'session':<32} {'startup':>7} {'serve':>7} {'cover%':>6} {'busy%':>6} {'gaps':>5} {'unc':>4} "
          f"{'tail':>6} {'stop':>5} {'clean':>5}  reason")
    for r in rows:
        print(f"{r['session']:<32} {cell(r['startup_s']):>7} {cell(r['serve_s']):>7} "
              f"{cell(None if r['coverage'] is None else 100 * r['coverage'], '{:.0f}'):>6} "
              f"{cell(None if r['busy_fraction'] is None else 100 * r['busy_fraction'], '{:.0f}'):>6} "
              f"{len(r['gaps_s']):>5} {len(r['uncertain_gaps']):>4} {cell(r['idle_tail_s']):>6} "
              f"{cell(r['end_after_last_sample_s']):>5} {cell(r['cleanup_ok']):>5}  {r['reason']}"
              + "".join(f"  [{e}]" for e in (r["telemetry_error"], r["receipt_error"]) if e))
    s, w = summary(rows), whatif(rows)
    print("\nbusy% is of observed time; cover% is observed / serve. stop is unverified unless clean is True.")
    print("summary:", json.dumps(s))
    print("what-if (engine-read activity only, an upper bound; see the module docstring):")
    for x in w:
        print(f"  idle timeout {x['timeout_min']:>2} min: {x['gaps_longer']} observed gaps longer, "
              f"{x['uncertain_gaps_longer']} uncertain gaps longer, {x['idle_stop_minutes_held']} idle minutes held "
              f"({x['held_sessions_used']} idle-stopped sessions used, {x['held_sessions_excluded']} excluded: "
              "no busy interval or tail not fully observed)")
    if a.json:
        a.json.write_text(json.dumps({"rows": rows, "summary": s, "whatif": w}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
