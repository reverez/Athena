"""Read-only analysis of Strata engine logs: one row per engine session (launch).

Parses the cumulative launch logs (config/strata-state/local-appdata/Strata/launch/*.engine.log) or any
log given with --log, splits them at 'engine started', and extracts the configuration the engine chose
(context, resident RAM budget, GPU expert-cache slots, VRAM, prompt-path lending coverage) and what every
request did (prompt tokens read vs reused, prefill time, decode tokens/s, draft acceptance, decode
expert-cache hit rate, expert bytes read from files). Never starts or touches an engine.

    python -B scripts/Analyze-EngineLogs.py [--since 2026-12-03] [--json out.json]
"""
import argparse
import glob
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "config" / "strata-state" / "local-appdata" / "Strata" / "launch"

RX = {
    "start": re.compile(r"\[strata\] (\S+ \S+) engine started: (.*)"),
    "req": re.compile(r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms .*?, (\d+) generated in (\d+) ms"
                      r".*?drafts accepted (\d+) of (\d+)"),
    "hit": re.compile(r"decode expert cache hit rate: [\d.]+% \((\d+) hits / (\d+) lookups\)"),
    "tiers": re.compile(r"since the start RAM (\d+) blobs, files (\d+) blobs ([\d.]+) MB read"),
    "cache": re.compile(r"expert cache (\d+) slots, ([\d.]+) GiB of VRAM"),
    "cache_auto": re.compile(r"expert cache auto: ([\d.]+) GiB free"),
    "lend": re.compile(r"(\d+) of the prompt path's (\d+) lendable slots keep their experts in RAM"),
    "lend2": re.compile(r"the prompt path's lend region: (\d+) of its (\d+) slots"),
    "budget_line": re.compile(r"RAM budget ([\d.]+) GiB: (\d+) of the ([\d.]+) GiB of experts"),
    "vram_free": re.compile(r"(\d+) MiB of VRAM free with everything loaded"),
    "guard": re.compile(r"memory guard: .*available ([\d.]+) GiB"),
    "prefill_lm": re.compile(r"layer-major .*?: (\d+) tokens in .*?(\d+) expert blobs streamed \(([\d.]+) MB\).*?; (\d+) ms"),
}


def flag(cmd, name, default=None):
    m = re.search(rf"--{name} (\S+)", cmd)
    return m.group(1) if m else default


def parse(path):
    sessions, cur = [], None
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = RX["start"].search(line)
        if m:
            cmd = m.group(2)
            cur = {"log": Path(path).name, "started": m.group(1), "context": int(flag(cmd, "max-context", 0) or 0),
                   "kv": flag(cmd, "kv"), "resident_budget_gib": float(flag(cmd, "resident-budget-gib", 0) or 0),
                   "mmap": "--mmap-experts" in cmd, "draft": flag(cmd, "draft"), "spec": flag(cmd, "spec"),
                   "workers": flag(cmd, "pool-workers"), "requests": [], "hits": 0, "lookups": 0,
                   "file_mb_total": 0.0, "prefill_streams": []}
            sessions.append(cur)
            continue
        if cur is None:
            continue
        for key in ("cache", "cache_auto", "lend", "lend2", "budget_line", "vram_free", "guard"):
            m = RX[key].search(line)
            if m and key not in cur:
                cur[key] = m.groups()
        m = RX["req"].search(line)
        if m:
            p, reused, read, read_ms, gen, gen_ms, acc, drafted = map(int, m.groups())
            cur["requests"].append({"prompt": p, "reused": reused, "read": read, "read_ms": read_ms, "gen": gen,
                                    "gen_ms": gen_ms, "accepted": acc, "drafted": drafted})
        m = RX["hit"].search(line)
        if m:
            cur["hits"] += int(m.group(1))
            cur["lookups"] += int(m.group(2))
        m = RX["tiers"].search(line)
        if m:
            cur["file_mb_total"] = float(m.group(3))
        m = RX["prefill_lm"].search(line)
        if m:
            cur["prefill_streams"].append({"tokens": int(m.group(1)), "blobs": int(m.group(2)),
                                           "mb": float(m.group(3)), "ms": int(m.group(4))})
    return sessions


def summarise(s):
    r = s["requests"]
    gen, gen_ms = sum(x["gen"] for x in r), sum(x["gen_ms"] for x in r)
    big = [x for x in r if x["read"] >= 1000]
    small = [x for x in r if 0 < x["read"] < 400]
    acc, drafted = sum(x["accepted"] for x in r), sum(x["drafted"] for x in r)
    out = {
        "log": s["log"], "started": s["started"], "context": s["context"], "kv": s["kv"],
        "budget_gib": s["resident_budget_gib"], "draft": s["draft"],
        "available_at_start_gib": float(s["guard"][0]) if "guard" in s else None,
        "gpu_cache_slots": int(s["cache"][0]) if "cache" in s else None,
        "gpu_cache_gib": float(s["cache"][1]) if "cache" in s else None,
        "vram_free_for_cache_gib": float(s["cache_auto"][0]) if "cache_auto" in s else None,
        "vram_free_loaded_mib": int(s["vram_free"][0]) if "vram_free" in s else None,
        "ram_experts": int(s["budget_line"][1]) if "budget_line" in s else 0,
        "lend_in_ram": (f"{s['lend'][0]}/{s['lend'][1]}" if "lend" in s else None),
        "requests": len(r), "generated": gen,
        "decode_tps": round(gen / (gen_ms / 1000), 2) if gen_ms else None,
        "prefill_tps_long": round(sum(x["read"] for x in big) / (sum(x["read_ms"] for x in big) / 1000), 1) if big else None,
        "turn_overhead_s": round(sum(x["read_ms"] for x in small) / len(small) / 1000, 2) if small else None,
        "reuse_pct": round(100 * sum(x["reused"] for x in r) / max(1, sum(x["prompt"] for x in r)), 1) if r else None,
        "draft_accept_pct": round(100 * acc / drafted, 1) if drafted else None,
        "decode_hit_pct": round(100 * s["hits"] / s["lookups"], 1) if s["lookups"] else None,
        "file_gb_read": round(s["file_mb_total"] / 1024, 1),
        "file_mb_per_generated_token": round(s["file_mb_total"] / gen, 1) if gen else None,
        "prefill_stream_gb_per_1k_tokens": (round(sum(x["mb"] for x in s["prefill_streams"]) / 1024
                                                  / (sum(x["tokens"] for x in s["prefill_streams"]) / 1000), 1)
                                            if s["prefill_streams"] else None),
    }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", action="append", help="engine log(s); default: all cumulative launch logs")
    ap.add_argument("--since", default="")
    ap.add_argument("--json")
    a = ap.parse_args()
    paths = a.log or sorted(glob.glob(str(LOGS / "*.engine.log")))
    rows = [summarise(s) for p in paths for s in parse(p) if s["started"] >= a.since and s["requests"]]
    rows.sort(key=lambda x: x["started"])
    cols = ["started", "context", "budget_gib", "available_at_start_gib", "gpu_cache_slots", "vram_free_for_cache_gib",
            "lend_in_ram", "requests", "generated", "decode_tps", "prefill_tps_long", "turn_overhead_s", "reuse_pct",
            "draft_accept_pct", "decode_hit_pct", "file_gb_read", "file_mb_per_generated_token"]
    print(" | ".join(cols))
    for x in rows:
        print(" | ".join("" if x[c] is None else str(x[c]) for c in cols))
    if a.json:
        Path(a.json).write_text(json.dumps(rows, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
