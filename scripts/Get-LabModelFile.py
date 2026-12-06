"""Lease-aware, resumable, verified download of one pinned model file.

Same verification rules as Get-LabModel.ps1 (pinned repo revision, exact size, SHA-256, 256 MiB range chunks with
Content-Range checks, .partial resume, >= 30 GiB disk headroom), plus one rule for sharing the SSD with inference:
before every chunk and every hashing block it waits while the inference lease is held or an engine
process is running, so download writes never land inside a supervised session's write budget.

Usage: python scripts/Get-LabModelFile.py --meta config/model-X.json --folder models/x [--file name]
Writes a receipt next to the target: <file>.download.json.
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hermeslab import lease  # noqa: E402

ENGINES = {"strata.exe", "inferssd-server.exe"}
CHUNK = 256 * 1024 * 1024
HASH_BLOCK = 64 * 1024 * 1024
HEADROOM = 30 * 1024 ** 3
POLL_S = 30


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def log(msg):
    print(f"{utc()} {msg}", flush=True)


def busy():
    authority = lease.inspect()
    if authority["holder"] or authority["stale"] or authority["barrier"]:
        return "inference authority busy or requires inspection"
    for p in psutil.process_iter(["name"]):
        if (p.info.get("name") or "").lower() in ENGINES:
            return f"engine running ({p.info['name']} pid {p.pid})"
    return None


def wait_idle(receipt):
    reason = busy()
    if not reason:
        return
    t0 = time.time()
    log(f"paused: {reason}")
    while busy():
        time.sleep(POLL_S)
    waited = time.time() - t0
    receipt["paused_s"] = round(receipt.get("paused_s", 0) + waited, 1)
    receipt["pauses"] = receipt.get("pauses", 0) + 1
    log(f"resumed after {waited:.0f} s")


def save(path, obj):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", required=True)
    ap.add_argument("--folder", required=True)
    ap.add_argument("--file")
    a = ap.parse_args()
    meta = json.loads((ROOT / a.meta).read_text(encoding="utf-8"))
    files = [f for f in meta["files"] if not a.file or f["rfilename"] == a.file]
    if len(files) != 1:
        sys.exit("expected exactly one file in metadata (use --file)")
    f = files[0]
    size, digest = int(f["size"]), f["lfs"]["sha256"].lower()
    target = ROOT / a.folder / f["rfilename"]
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".partial")
    rpath = target.with_name(target.name + ".download.json")
    receipt = json.loads(rpath.read_text(encoding="utf-8")) if rpath.exists() else {}
    receipt.update(repo=meta["repo"], revision=meta["revision"], file=f["rfilename"], size=size, sha256_expected=digest,
                   target=str(target.relative_to(ROOT)), status="running", last_start=utc())
    receipt.setdefault("first_start", receipt["last_start"])
    save(rpath, receipt)

    if target.exists():
        sys.exit(f"target already exists: {target} (verify manually; not overwriting)")
    url = f"https://huggingface.co/{meta['repo']}/resolve/{meta['revision']}/{f['rfilename']}"
    have = part.stat().st_size if part.exists() else 0
    if have > size:
        sys.exit("partial larger than expected")
    while have < size:
        wait_idle(receipt)
        if shutil.disk_usage(target.parent).free < (size - have) + HEADROOM:
            receipt["status"] = "failed: disk headroom below 30 GiB"
            save(rpath, receipt)
            sys.exit(receipt["status"])
        last = min(size - 1, have + CHUNK - 1)
        chunk, hdr = part.with_suffix(".chunk"), part.with_suffix(".headers")
        r = subprocess.run(["curl.exe", "--fail", "--location", "--retry", "3", "--connect-timeout", "20", "--max-time", "300",
                            "--speed-limit", "16384", "--speed-time", "30", "--silent", "--show-error",
                            "--range", f"{have}-{last}", "--dump-header", str(hdr), "--output", str(chunk), url])
        if r.returncode != 0:
            log(f"chunk failed (curl {r.returncode}); retrying in 60 s")
            receipt["chunk_failures"] = receipt.get("chunk_failures", 0) + 1
            save(rpath, receipt)
            if receipt["chunk_failures"] > 20:
                receipt["status"] = "failed: too many chunk failures"
                save(rpath, receipt)
                sys.exit(receipt["status"])
            time.sleep(60)
            continue
        ranges = [l.split(":", 1)[1].strip() for l in hdr.read_text(errors="replace").splitlines() if l.lower().startswith("content-range:")]
        if not ranges or ranges[-1] != f"bytes {have}-{last}/{size}" or chunk.stat().st_size != last - have + 1:
            receipt["status"] = f"failed: unexpected range/length ({ranges[-1:] if ranges else None})"
            save(rpath, receipt)
            sys.exit(receipt["status"])
        with open(part, "ab") as out, open(chunk, "rb") as inp:
            shutil.copyfileobj(inp, out, 8 * 1024 * 1024)
        chunk.unlink()
        hdr.unlink()
        have = part.stat().st_size
        receipt["bytes"] = have
        save(rpath, receipt)
        log(f"progress {100 * have / size:.1f}% ({have} bytes)")

    log("hashing")
    h = hashlib.sha256()
    with open(part, "rb") as fh:
        while True:
            wait_idle(receipt)
            block = fh.read(HASH_BLOCK)
            if not block:
                break
            h.update(block)
    got = h.hexdigest()
    receipt["sha256_actual"] = got
    if part.stat().st_size != size or got != digest:
        receipt["status"] = "failed: size or SHA-256 mismatch (partial kept for inspection)"
        save(rpath, receipt)
        sys.exit(receipt["status"])
    os.replace(part, target)
    receipt.update(status="verified", finished=utc())
    save(rpath, receipt)
    log(f"verified {target}")


if __name__ == "__main__":
    main()
