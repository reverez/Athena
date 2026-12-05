"""Summarize one Strata experiment arm from its own engine session only.

engine.log in an experiment folder is a copy of Strata's cumulative launch log, so only the lines
after the last "engine started" belong to the arm. Prints one JSON object; --table prints a compact
comparison of several arms.
"""
import argparse
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROMPT = re.compile(r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\), "
                    r"(\d+) generated in (\d+) ms \(([\d.]+) tok/s\), drafts accepted (\d+) of (\d+)")
HIT = re.compile(r"decode expert cache hit rate: ([\d.]+)%")
FILES = re.compile(r"files \d+ blobs ([\d.]+) MB read")
RAMTIER = re.compile(r"since the start RAM (\d+) blobs")


def summarize(run):
    run = (ROOT / "experiments" / run).resolve()
    if run.parent != (ROOT / "experiments").resolve():
        raise SystemExit(f"Invalid run {run}")
    lines = (run / "engine.log").read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(i for i, l in enumerate(lines) if "engine started" in l)
    session = lines[start:]
    requests, prev_files = [], 0.0
    for i, l in enumerate(session):
        m = PROMPT.search(l)
        if not m:
            continue
        req = {"prompt_tokens": int(m[1]), "reused": int(m[2]), "read": int(m[3]),
               "prefill_s": int(m[4]) / 1000, "prefill_tps": float(m[5]), "generated": int(m[6]),
               "decode_s": int(m[7]) / 1000, "decode_tps": float(m[8]),
               "drafts": f"{m[9]}/{m[10]}"}
        for nxt in session[i + 1:i + 4]:
            if (h := HIT.search(nxt)):
                req["gpu_hit_pct"] = float(h[1])
            if (f := FILES.search(nxt)):
                req["file_tier_logical_gb"] = round((float(f[1]) - prev_files) / 1000, 1)
                prev_files = float(f[1])
            if (r := RAMTIER.search(nxt)):
                req["ram_tier_blobs_cumulative"] = int(r[1])
        requests.append(req)
    settings = [l.strip()[:240] for l in session if re.search(
        r"pool workers on|prefill plan:|PROMPT_DIRECT|prompt path's expert reads|resident RAM mode|RAM copy|"
        r"file tier reads|stall|parked \d+ of|ram-keep|STRATA_[A-Z_]+=\S+ (is|:)", l)]
    out = {"run": run.name, "requests": requests, "settings_lines": settings[:12]}
    for name in ("arm.json", "disk-stages.json", "repair-result.json"):
        if (run / name).exists():
            out[name.split(".")[0]] = json.loads((run / name).read_text(encoding="utf-8"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--table", action="store_true")
    a = ap.parse_args()
    for run in a.runs:
        s = summarize(run)
        if not a.table:
            print(json.dumps(s, indent=2))
            continue
        big = [r for r in s["requests"] if r["prompt_tokens"] > 100] or s["requests"][-1:]
        r = big[-1]
        disk = {d["stage"]: d for d in s.get("disk-stages", {}).get("stages", [])}
        work = disk.get("repair") or disk.get("primary-batch") or {}
        res = s.get("repair-result", {})
        print(f"{s['run']}: prompt {r['prompt_tokens']} prefill {r['prefill_s']:.1f}s ({r['prefill_tps']}) "
              f"decode {r['generated']} in {r['decode_s']:.1f}s ({r['decode_tps']}) hit {r.get('gpu_hit_pct')}% "
              f"logical {r.get('file_tier_logical_gb')}GB disk {work.get('system_disk_read_gib')}GiB "
              f"minRAM {work.get('minimum_available_gib_run')} req {res.get('request_seconds', 0):.1f}s "
              f"sha {str(res.get('candidate_sha256'))[:12]} err {res.get('error')}")


if __name__ == "__main__":
    main()
