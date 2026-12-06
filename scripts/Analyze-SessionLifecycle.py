"""Read-only lifecycle analysis of supervised inference sessions (roadmap M2: startup, work, idle, shutdown).

For each session receipt in state/sessions/<id>/ (receipt.json + telemetry.jsonl) it reports:

- startup: daemon start -> engine ready;
- serve time, and busy time: serve samples whose owned-engine reads are at or above the daemon's
  engine-busy threshold (hermeslab.activity.ENGINE_BUSY_READ_MIB_S, 32 MiB/s);
- the gaps between busy periods while serving, and the idle tail from the last busy sample to the end;
- shutdown: last telemetry sample -> receipt end (engine stop and verified cleanup);
- memory held: mean owned-engine working set and dedicated GPU memory while serving.

A what-if table counts, for candidate idle timeouts, how many in-session gaps exceed the timeout (each
would have unloaded a session that was still in use and costs a relaunch) and the idle minutes an
idle-stopped session would have held. It is a counterfactual from engine reads only: client work that
reads nothing from the engine (an agent's tool run, a person typing) appears as a gap, so the gap counts
are an upper bound on what the engine signal alone would interrupt, not a prediction of user impact.
Never starts, stops or touches an engine; reads local receipts only.

    python -B scripts/Analyze-SessionLifecycle.py [--sessions state/sessions] [--since 20261206] [--json out.json]
"""
import argparse
import datetime
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
BUSY_MIB_S = 32.0          # hermeslab.activity.ENGINE_BUSY_READ_MIB_S
MAX_SAMPLE_S = 10.0        # a longer interval between samples is a telemetry gap, not busy or idle time
TIMEOUTS_MIN = (1, 3, 5, 10, 20)


def _utc(text):
    return datetime.datetime.fromisoformat(text) if text else None


def _seconds(a, b):
    return None if a is None or b is None else round((b - a).total_seconds(), 1)


def analyze(receipt, samples, busy_mib_s=BUSY_MIB_S, max_sample_s=MAX_SAMPLE_S):
    """Pure. receipt: the session receipt dict; samples: telemetry dicts in time order. Returns metrics."""
    started, ready, ended = _utc(receipt.get("started")), _utc(receipt.get("ready_at")), _utc(receipt.get("ended"))
    serve = [s for s in samples if s.get("stage") == "serve"]
    busy_s, gaps, run_start, last_busy_time, last_busy_utc = 0.0, [], None, None, None
    for cur, nxt in zip(serve, serve[1:] + [None]):
        busy = (cur.get("engine_read_mib_s") or 0.0) >= busy_mib_s
        step = None if nxt is None else nxt["time"] - cur["time"]
        if busy:
            if last_busy_time is not None and cur["time"] - last_busy_time > max_sample_s:
                gaps.append(round(cur["time"] - last_busy_time, 1))
            if step is not None and 0 < step <= max_sample_s:
                busy_s += step
            last_busy_time, last_busy_utc = cur["time"], cur.get("utc")
    last_sample = _utc(samples[-1]["utc"]) if samples else None
    tail = _seconds(_utc(last_busy_utc), ended) if last_busy_utc else None
    serve_s = _seconds(ready, ended)

    def mean(key):
        values = [s[key] for s in serve if isinstance(s.get(key), (int, float))]
        return round(statistics.fmean(values), 2) if values else None

    return {
        "model": receipt.get("model"), "reason": receipt.get("reason"),
        "started": receipt.get("started"),
        "startup_s": _seconds(started, ready), "serve_s": serve_s, "busy_s": round(busy_s, 1),
        "busy_fraction": round(busy_s / serve_s, 3) if serve_s else None,
        "gaps_s": gaps, "idle_tail_s": tail,
        "shutdown_s": _seconds(last_sample, ended),
        "mean_engine_wset_gib": mean("engine_wset_gib"), "mean_engine_gpu_dedicated_gib": mean("engine_gpu_dedicated_gib"),
        "cleanup_ok": receipt.get("cleanup_ok"), "samples": len(samples),
    }


def idle_stop(row):
    return str(row.get("reason") or "").startswith("idle for")


def whatif(rows, timeouts_min=TIMEOUTS_MIN):
    """Pure. For each timeout: in-session gaps longer than it, and idle minutes held by idle-stopped sessions."""
    out = []
    for minutes in timeouts_min:
        limit = minutes * 60
        interruptions = sum(1 for r in rows for g in r["gaps_s"] if g > limit)
        held = sum(min(r["idle_tail_s"], limit) for r in rows if idle_stop(r) and r["idle_tail_s"] is not None)
        out.append({"timeout_min": minutes, "gaps_longer": interruptions, "idle_stop_minutes_held": round(held / 60, 1)})
    return out


def summary(rows):
    def med(key):
        values = [r[key] for r in rows if r[key] is not None]
        return round(statistics.median(values), 1) if values else None

    gaps = sorted(g for r in rows for g in r["gaps_s"])
    return {"sessions": len(rows), "median_startup_s": med("startup_s"), "median_shutdown_s": med("shutdown_s"),
            "median_busy_fraction": med("busy_fraction"), "gaps": len(gaps),
            "longest_gaps_s": gaps[-5:][::-1], "idle_stopped": sum(1 for r in rows if idle_stop(r))}


def load(session_dir):
    """(receipt, samples) or None when the session has no receipt."""
    try:
        receipt = json.loads((session_dir / "receipt.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    samples = []
    try:
        with (session_dir / "telemetry.jsonl").open(encoding="utf-8") as f:
            for line in f:
                try:
                    samples.append(json.loads(line))
                except ValueError:
                    continue  # a torn final line from an interrupted writer
    except FileNotFoundError:
        pass
    samples = [s for s in samples if isinstance(s.get("time"), (int, float)) and s.get("utc")]
    return receipt, samples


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
        row = analyze(*loaded)
        row["session"] = d.name
        rows.append(row)
    print(f"{'session':<32} {'startup':>7} {'serve':>7} {'busy%':>6} {'gaps':>5} {'tail':>6} {'stop':>5}  reason")
    for r in rows:
        pct = "-" if r["busy_fraction"] is None else f"{100 * r['busy_fraction']:.0f}"
        print(f"{r['session']:<32} {r['startup_s'] or '-':>7} {r['serve_s'] or '-':>7} {pct:>6} {len(r['gaps_s']):>5} "
              f"{r['idle_tail_s'] if r['idle_tail_s'] is not None else '-':>6} {r['shutdown_s'] if r['shutdown_s'] is not None else '-':>5}  "
              f"{r['reason']}")
    s, w = summary(rows), whatif(rows)
    print("\nsummary:", json.dumps(s))
    print("what-if (engine-read activity only; see the module docstring):")
    for x in w:
        print(f"  idle timeout {x['timeout_min']:>2} min: {x['gaps_longer']} in-session gaps longer, "
              f"{x['idle_stop_minutes_held']} idle minutes held by idle-stopped sessions")
    if a.json:
        a.json.write_text(json.dumps({"rows": rows, "summary": s, "whatif": w}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
