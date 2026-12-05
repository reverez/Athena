"""Read-only drive capability probe on the existing expert pack (no writes, no page-cache pollution).

Issues random, 4 KiB-aligned, unbuffered (FILE_FLAG_NO_BUFFERING) reads of a fixed block size from
one large file using N threads, each with its own handle and one outstanding read (so N = queue depth).
Unbuffered reads bypass the Windows file cache, so the result measures the drive, not RAM.
"""
import argparse
import ctypes
import json
import random
import threading
import time
from ctypes import wintypes
from pathlib import Path

GENERIC_READ = 0x80000000
FILE_SHARE_READ = 0x1
FILE_SHARE_WRITE = 0x2
OPEN_EXISTING = 3
FILE_FLAG_NO_BUFFERING = 0x20000000
FILE_FLAG_SEQUENTIAL_SCAN = 0x08000000
MEM_COMMIT_RESERVE = 0x3000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04
INVALID = ctypes.c_void_p(-1).value

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
k32.CreateFileW.restype = ctypes.c_void_p
k32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
k32.VirtualAlloc.restype = ctypes.c_void_p
k32.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD]
k32.CloseHandle.argtypes = [ctypes.c_void_p]


class OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t),
                ("Offset", wintypes.DWORD), ("OffsetHigh", wintypes.DWORD), ("hEvent", wintypes.HANDLE)]


k32.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                         ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(OVERLAPPED)]


def run(path, block, threads, seconds, seed):
    size = path.stat().st_size
    slots = (size - block) // 4096
    totals = [0] * threads
    counts = [0] * threads
    errors = []
    stop = time.perf_counter() + seconds

    def worker(i):
        rng = random.Random(seed * 1000 + i)
        h = k32.CreateFileW(str(path), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, None,
                            OPEN_EXISTING, FILE_FLAG_NO_BUFFERING, None)
        if h in (None, INVALID):
            errors.append(ctypes.get_last_error())
            return
        buf = k32.VirtualAlloc(None, block, MEM_COMMIT_RESERVE, PAGE_READWRITE)
        got = wintypes.DWORD()
        try:
            while time.perf_counter() < stop:
                off = rng.randrange(slots) * 4096
                ov = OVERLAPPED(0, 0, off & 0xFFFFFFFF, off >> 32, None)
                if not k32.ReadFile(h, buf, block, ctypes.byref(got), ctypes.byref(ov)):
                    errors.append(ctypes.get_last_error())
                    return
                totals[i] += got.value
                counts[i] += 1
        finally:
            k32.VirtualFree(buf, 0, MEM_RELEASE)
            k32.CloseHandle(h)

    started = time.perf_counter()
    pool = [threading.Thread(target=worker, args=(i,)) for i in range(threads)]
    for t in pool:
        t.start()
    for t in pool:
        t.join()
    elapsed = time.perf_counter() - started
    if errors:
        raise OSError(f"ReadFile/CreateFile failed: {errors[:3]}")
    total = sum(totals)
    return {"block_bytes": block, "queue_depth": threads, "seconds": round(elapsed, 3),
            "bytes": total, "reads": sum(counts), "gib_per_s": round(total / elapsed / 2**30, 3),
            "mean_latency_ms": round(elapsed * threads / max(1, sum(counts)) * 1000, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, required=True)
    ap.add_argument("--blocks", default="65536,2097152")
    ap.add_argument("--depths", default="1,4,10,16,32")
    ap.add_argument("--seconds", type=float, default=4.0)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--output", type=Path)
    a = ap.parse_args()
    results = []
    for block in (int(b) for b in a.blocks.split(",")):
        for qd in (int(d) for d in a.depths.split(",")):
            r = run(a.file, block, qd, a.seconds, a.seed)
            print(json.dumps(r), flush=True)
            results.append(r)
    if a.output:
        a.output.write_text(json.dumps({"file": str(a.file), "file_bytes": a.file.stat().st_size,
                                        "method": "random 4KiB-aligned unbuffered ReadFile, one handle and one "
                                                  "outstanding read per thread", "results": results}, indent=2),
                            encoding="utf-8")


if __name__ == "__main__":
    main()
