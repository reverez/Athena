"""Measure idle system I/O, paging and memory with the supervisor's sampler (read-only). No inference."""
import argparse
import datetime
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import resource_supervisor as rs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--seconds", type=int, default=60)
ap.add_argument("--interval", type=float, default=2.0)
a = ap.parse_args()
out = ROOT / "experiments" / ("idle-baseline-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
out.mkdir()
s = rs.Sampler()
w0 = rs.top_writers()
rows = []
end = time.monotonic() + a.seconds
while time.monotonic() < end:
    time.sleep(a.interval)
    rows.append(s.sample())
w1 = rs.top_writers()
(out / "samples.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")


def stat(k):
    v = [r[k] for r in rows if r.get(k) is not None]
    return None if not v else {"min": min(v), "median": statistics.median(v), "max": max(v)}


span = rows[-1]["time"] - rows[0]["time"]
summary = {"seconds": round(span, 1), "samples": len(rows),
           "system_write_gib": round((rows[-1]["disk_write_bytes"] - rows[0]["disk_write_bytes"]) / 2**30, 4),
           "system_write_mib_per_min": round((rows[-1]["disk_write_bytes"] - rows[0]["disk_write_bytes"]) / 2**20 / span * 60, 2),
           "system_read_gib": round((rows[-1]["disk_read_bytes"] - rows[0]["disk_read_bytes"]) / 2**30, 4),
           "disk_write_mib_s": stat("disk_write_mib_s"), "page_write_mib_s": stat("page_write_mib_s"),
           "pages_input_s": stat("pages_input_s"), "available_gib": stat("available_gib"),
           "commit_ratio": stat("commit_ratio"), "pagefile_usage_pct": stat("pagefile_usage_pct"),
           "gpu_temp_c": stat("gpu_temp_c"), "unavailable_sensors": rs.Sampler.UNAVAILABLE,
           "top_logical_writers": rs.writer_deltas(w0, w1)}
rs.write_atomic(out / "summary.json", summary)
print(out.name)
print(json.dumps(summary, indent=2))
