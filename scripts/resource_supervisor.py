"""Hermes-Lab resource supervisor: telemetry sampling, a pure safety policy, admission and receipts.

Design rules
- Read-only, supported Windows interfaces only: psutil, PDH performance counters, GetPerformanceInfo,
  nvidia-smi. NO raw storage/NVMe IOCTLs (one crashed this laptop on 2026-12-05; see the journal).
- A sensor that cannot be read is recorded as None with a reason, never guessed.
- evaluate() is pure (sample + state + policy -> decision) so it is unit-tested with simulated telemetry.
- Telemetry is small JSONL (one line every few seconds) so the supervisor does not cause heavy writes.

Policy values are conservative, temporary investigation limits chosen from measured lab receipts and
OS behaviour, NOT manufacturer-certified safe limits. SSD temperature is unavailable without a raw query,
so no SSD temperature threshold is enforced; this is recorded in every receipt.
"""
from __future__ import annotations

import ctypes
import dataclasses
import datetime
import json
import os
import shutil
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

import psutil

GiB = 2**30


@dataclasses.dataclass
class Policy:
    min_available_warn_gib: float = 3.0
    min_available_abort_gib: float = 2.0
    low_memory_grace_s: float = 6.0          # sustained below abort level before aborting
    commit_warn_ratio: float = 0.90
    commit_abort_ratio: float = 0.97
    session_write_warn_gib: float = 4.0      # system-wide physical writes since session start
    session_write_abort_gib: float = 12.0
    page_write_warn_mib_s: float = 64.0      # pagefile-backed page writes, rolling
    gpu_temp_warn_c: float = 83.0
    gpu_temp_abort_c: float = 90.0
    free_disk_reserve_gib: float = 20.0
    stale_after_s: float = 15.0              # a telemetry gap longer than this aborts (cannot supervise)
    max_runtime_s: float | None = None

    @classmethod
    def load(cls, path: Path | None):
        if path and path.is_file():
            return cls(**json.loads(path.read_text(encoding="utf-8")))
        return cls()


@dataclasses.dataclass
class State:
    started: float
    disk_write_bytes0: int | None
    low_since: float | None = None
    last_sample_time: float | None = None
    warnings: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Decision:
    level: str            # "ok" | "warn" | "abort"
    reasons: list


def evaluate(sample: dict, state: State, policy: Policy) -> Decision:
    """Pure policy decision. sample keys: time (monotonic s), available_gib, commit_ratio,
    disk_write_bytes, page_write_mib_s, gpu_temp_c, free_disk_gib (any may be None)."""
    now = sample["time"]
    warn, abort = [], []
    if state.last_sample_time is not None and now - state.last_sample_time > policy.stale_after_s:
        abort.append(f"stale telemetry: {now - state.last_sample_time:.1f} s since the previous sample")
    state.last_sample_time = now

    avail = sample.get("available_gib")
    if avail is None:
        abort.append("available RAM unreadable")
    else:
        if avail < policy.min_available_abort_gib:
            state.low_since = state.low_since if state.low_since is not None else now
            if now - state.low_since >= policy.low_memory_grace_s:
                abort.append(f"available RAM {avail:.2f} GiB below {policy.min_available_abort_gib} GiB "
                             f"for {now - state.low_since:.1f} s")
            else:
                warn.append(f"available RAM {avail:.2f} GiB below abort level (grace running)")
        else:
            state.low_since = None
            if avail < policy.min_available_warn_gib:
                warn.append(f"available RAM {avail:.2f} GiB below {policy.min_available_warn_gib} GiB")

    ratio = sample.get("commit_ratio")
    if ratio is not None:
        if ratio >= policy.commit_abort_ratio:
            abort.append(f"commit charge at {ratio:.1%} of the commit limit")
        elif ratio >= policy.commit_warn_ratio:
            warn.append(f"commit charge at {ratio:.1%} of the commit limit")

    wb = sample.get("disk_write_bytes")
    if wb is not None and state.disk_write_bytes0 is not None:
        written = (wb - state.disk_write_bytes0) / GiB
        if written >= policy.session_write_abort_gib:
            abort.append(f"session system-wide writes {written:.2f} GiB >= {policy.session_write_abort_gib} GiB budget")
        elif written >= policy.session_write_warn_gib:
            warn.append(f"session system-wide writes {written:.2f} GiB >= {policy.session_write_warn_gib} GiB")

    pw = sample.get("page_write_mib_s")
    if pw is not None and pw >= policy.page_write_warn_mib_s:
        warn.append(f"page writes {pw:.0f} MiB/s (possible paging)")

    gt = sample.get("gpu_temp_c")
    if gt is not None:
        if gt >= policy.gpu_temp_abort_c:
            abort.append(f"GPU {gt:.0f} C >= {policy.gpu_temp_abort_c} C")
        elif gt >= policy.gpu_temp_warn_c:
            warn.append(f"GPU {gt:.0f} C >= {policy.gpu_temp_warn_c} C")

    fd = sample.get("free_disk_gib")
    if fd is not None and fd < policy.free_disk_reserve_gib:
        abort.append(f"free disk {fd:.1f} GiB below the {policy.free_disk_reserve_gib} GiB reserve")

    if policy.max_runtime_s is not None and now - state.started > policy.max_runtime_s:
        abort.append(f"runtime {now - state.started:.0f} s exceeds {policy.max_runtime_s:.0f} s")

    if abort:
        return Decision("abort", abort + warn)
    if warn:
        for w in warn:
            if w not in state.warnings:
                state.warnings.append(w)
        return Decision("warn", warn)
    return Decision("ok", [])


# ---------------------------------------------------------------- admission

# Measured 2026-12-03/05: peak RAM consumed by a Strata Qwen session = resident budget + overhead
# (system-wide, so other processes count too). 4K runs: 3.5-4.85 GiB. 64K/q4_0 runs: 4.15, 4.63 and
# 5.98 GiB (16:00 parcel-ledger repeat, 6 GiB budget), so the 64K estimate was raised from 5.0 to 6.0.
TESTED_BUDGETS_GIB = (8, 6, 4, 1)
OVERHEAD_GIB = {"4k": 5.0, "64k": 6.0}
ADMISSION_RESERVE_GIB = 3.5


def admit_ram_budget(available_gib: float, context: int, requested: int | str = "auto") -> dict:
    """Choose the largest tested RAM budget whose predicted minimum available RAM stays above the
    reserve. Returns a record including refusals; never silently exceeds the request."""
    overhead = OVERHEAD_GIB["64k" if context > 4096 else "4k"]
    candidates = TESTED_BUDGETS_GIB if requested == "auto" else tuple(b for b in TESTED_BUDGETS_GIB if b <= int(requested))
    for b in candidates:
        predicted_min = available_gib - b - overhead
        if predicted_min >= ADMISSION_RESERVE_GIB:
            return {"requested": requested, "selected_gib": b, "available_gib": round(available_gib, 2),
                    "predicted_peak_use_gib": b + overhead, "predicted_min_available_gib": round(predicted_min, 2),
                    "reason": f"largest tested budget leaving >= {ADMISSION_RESERVE_GIB} GiB (overhead estimate {overhead} GiB)"}
    return {"requested": requested, "selected_gib": None, "available_gib": round(available_gib, 2),
            "reason": f"no tested budget leaves {ADMISSION_RESERVE_GIB} GiB; refusing to launch the large model"}


# ---------------------------------------------------------------- sensors

class _PDH:
    """Minimal PDH reader for a few rate counters. Unavailable counters read as None."""

    def __init__(self, paths):
        self.ok = False
        try:
            self.pdh = ctypes.WinDLL("pdh")
            self.q = ctypes.c_void_p()
            if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.q)):
                return
            self.c = {}
            for name, path in paths.items():
                h = ctypes.c_void_p()
                if self.pdh.PdhAddEnglishCounterW(self.q, ctypes.c_wchar_p(path), None, ctypes.byref(h)) == 0:
                    self.c[name] = h
            self.pdh.PdhCollectQueryData(self.q)
            self.ok = True
        except OSError:
            pass

    def read(self):
        if not self.ok:
            return {}
        class V(ctypes.Structure):
            _fields_ = [("CStatus", wintypes.DWORD), ("pad", wintypes.DWORD), ("value", ctypes.c_double)]
        self.pdh.PdhCollectQueryData(self.q)
        out = {}
        for name, h in self.c.items():
            v = V()
            st = self.pdh.PdhGetFormattedCounterValue(h, 0x200, None, ctypes.byref(v))  # PDH_FMT_DOUBLE
            out[name] = v.value if st == 0 else None
        return out


class _PerfInfo(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("CommitTotal", ctypes.c_size_t), ("CommitLimit", ctypes.c_size_t),
                ("CommitPeak", ctypes.c_size_t), ("PhysicalTotal", ctypes.c_size_t),
                ("PhysicalAvailable", ctypes.c_size_t), ("SystemCache", ctypes.c_size_t),
                ("KernelTotal", ctypes.c_size_t), ("KernelPaged", ctypes.c_size_t),
                ("KernelNonpaged", ctypes.c_size_t), ("PageSize", ctypes.c_size_t),
                ("HandleCount", wintypes.DWORD), ("ProcessCount", wintypes.DWORD), ("ThreadCount", wintypes.DWORD)]


def commit_info():
    pi = _PerfInfo()
    pi.cb = ctypes.sizeof(pi)
    if not ctypes.WinDLL("psapi").GetPerformanceInfo(ctypes.byref(pi), pi.cb):
        return None, None
    return pi.CommitTotal * pi.PageSize / GiB, pi.CommitLimit * pi.PageSize / GiB


def gpu_reading():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"gpu_temp_c": None, "gpu_note": "nvidia-smi not found"}
    try:
        out = subprocess.run([exe, "--query-gpu=temperature.gpu,memory.used,memory.total,utilization.gpu,clocks_throttle_reasons.active",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5).stdout.strip()
        t, used, total, util, thr = [x.strip() for x in out.split(",")]
        return {"gpu_temp_c": float(t), "gpu_mem_used_mib": float(used), "gpu_mem_total_mib": float(total),
                "gpu_util_pct": float(util), "gpu_throttle_reasons": thr}
    except Exception as e:  # noqa: BLE001 - record, never guess
        return {"gpu_temp_c": None, "gpu_note": f"nvidia-smi failed: {e}"}


class Sampler:
    UNAVAILABLE = {"ssd_temp_c": "raw NVMe queries disabled after a crash; Get-StorageReliabilityCounter needs admin",
                   "cpu_temp_c": "no supported non-admin CPU temperature interface"}

    def __init__(self, drive_root="C:\\", gpu_every_s=10.0):
        self.drive_root = drive_root
        self.gpu_every_s = gpu_every_s
        self._gpu, self._gpu_t = {}, 0.0
        self.pdh = _PDH({"page_writes_s": r"\Memory\Page Writes/sec", "pages_output_s": r"\Memory\Pages Output/sec",
                         "pages_input_s": r"\Memory\Pages Input/sec",
                         "disk_write_bps": r"\PhysicalDisk(_Total)\Disk Write Bytes/sec",
                         "disk_read_bps": r"\PhysicalDisk(_Total)\Disk Read Bytes/sec",
                         "pagefile_usage_pct": r"\Paging File(_Total)\% Usage"})

    def sample(self):
        now = time.monotonic()
        vm = psutil.virtual_memory()
        commit, limit = commit_info()
        io = psutil.disk_io_counters()
        rates = self.pdh.read()
        if now - self._gpu_t >= self.gpu_every_s:
            self._gpu, self._gpu_t = gpu_reading(), now
        pages_out = rates.get("pages_output_s")
        return {
            "time": now, "utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "available_gib": round(vm.available / GiB, 3),
            "commit_gib": None if commit is None else round(commit, 3),
            "commit_limit_gib": None if limit is None else round(limit, 3),
            "commit_ratio": None if not limit else round(commit / limit, 4),
            "disk_write_bytes": io.write_bytes if io else None, "disk_read_bytes": io.read_bytes if io else None,
            "disk_write_mib_s": None if rates.get("disk_write_bps") is None else round(rates["disk_write_bps"] / 2**20, 2),
            "disk_read_mib_s": None if rates.get("disk_read_bps") is None else round(rates["disk_read_bps"] / 2**20, 2),
            "pages_output_s": pages_out,
            "page_write_mib_s": None if pages_out is None else round(pages_out * 4096 / 2**20, 2),
            "pages_input_s": rates.get("pages_input_s"), "pagefile_usage_pct": rates.get("pagefile_usage_pct"),
            "free_disk_gib": round(shutil.disk_usage(self.drive_root).free / GiB, 2),
            **self._gpu, "ssd_temp_c": None, "cpu_temp_c": None,
        }


class _PDHArray:
    """Wildcard PDH counters read as {instance: value} (e.g. per-process GPU memory). Read-only."""

    class _Item(ctypes.Structure):
        _fields_ = [("name", ctypes.c_wchar_p), ("CStatus", wintypes.DWORD), ("pad", wintypes.DWORD),
                    ("value", ctypes.c_double)]

    def __init__(self, paths):
        self.ok, self.c = False, {}
        try:
            self.pdh = ctypes.WinDLL("pdh")
            self.q = ctypes.c_void_p()
            if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.q)):
                return
            for name, path in paths.items():
                h = ctypes.c_void_p()
                if self.pdh.PdhAddEnglishCounterW(self.q, ctypes.c_wchar_p(path), None, ctypes.byref(h)) == 0:
                    self.c[name] = h
            self.ok = bool(self.c)
        except OSError:
            pass

    def read(self):
        if not self.ok or self.pdh.PdhCollectQueryData(self.q):
            return {}
        out = {}
        for name, h in self.c.items():
            size, count = wintypes.DWORD(0), wintypes.DWORD(0)
            self.pdh.PdhGetFormattedCounterArrayW(h, 0x200, ctypes.byref(size), ctypes.byref(count), None)
            if not size.value:
                continue
            buf = ctypes.create_string_buffer(size.value)
            if self.pdh.PdhGetFormattedCounterArrayW(h, 0x200, ctypes.byref(size), ctypes.byref(count), buf):
                continue
            items = ctypes.cast(buf, ctypes.POINTER(self._Item))
            out[name] = {items[i].name: items[i].value for i in range(count.value) if items[i].CStatus in (0, 1)}
        return out


class EngineMeter:
    """Per-process accounting for owned engine processes: physical working set (current/peak), private
    commit, bytes read/written by the process, and WDDM dedicated/shared GPU memory. Separates the
    engine's own footprint from system-wide changes caused by other applications."""

    ENGINE_NAMES = ("strata.exe", "inferssd-server.exe", "inferssd.exe")

    def __init__(self, gpu_every_s=10.0):
        self.gpu = _PDHArray({"dedicated": r"\GPU Process Memory(*)\Dedicated Usage",
                              "shared": r"\GPU Process Memory(*)\Shared Usage"})
        self.gpu_every_s, self._gpu_t, self._gpu = gpu_every_s, 0.0, {}
        self.peak_wset = 0.0

    def read(self, pids):
        procs = []
        for pid in pids:
            try:
                p = psutil.Process(pid)
                if p.name().lower() in self.ENGINE_NAMES:
                    procs.append(p)
            except psutil.Error:
                continue
        if not procs:
            return {}
        wset = peak = private = read = write = 0
        for p in procs:
            try:
                m, io = p.memory_info(), p.io_counters()
                wset, peak, private = wset + m.wset, peak + m.peak_wset, private + m.private
                read, write = read + io.read_bytes, write + io.write_bytes
            except psutil.Error:
                continue
        out = {"engine_wset_gib": round(wset / GiB, 3), "engine_peak_wset_gib": round(peak / GiB, 3),
               "engine_private_gib": round(private / GiB, 3), "engine_read_gib": round(read / GiB, 2),
               "engine_write_gib": round(write / GiB, 3)}
        self.peak_wset = max(self.peak_wset, out["engine_peak_wset_gib"])
        now = time.monotonic()
        if now - self._gpu_t >= self.gpu_every_s:
            self._gpu_t, self._gpu = now, {}
            tags = tuple(f"pid_{p.pid}_" for p in procs)
            for kind, inst in self.gpu.read().items():
                self._gpu[f"engine_gpu_{kind}_gib"] = round(
                    sum(v for k, v in inst.items() if k and k.startswith(tags)) / GiB, 3)
        out.update(self._gpu)
        return out


READMIT_MARGIN_GIB = 1.0        # hysteresis: an upgrade must still be admitted with 1 GiB less available
READMIT_MIN_INTERVAL_S = 600    # at most one budget upgrade per 10 minutes of session life
MIN_START_GIB = 12.0            # the separate Strata start gate (registry min_free_gib)


def readmit(current_gib, available_gib, engine_wset_gib, context, session_age_s,
            min_interval_s=READMIT_MIN_INTERVAL_S, margin_gib=READMIT_MARGIN_GIB, min_start_gib=MIN_START_GIB):
    """Decide, at a boundary where no request is in flight, whether relaunching the engine with another
    tested RAM budget is justified. The engine cannot resize its RAM tier live, so any change is a
    controlled relaunch. Pure function: the caller measures, this decides, the daemon re-admits itself.

    equivalent = available RAM + the engine's own working set (what would be available with it stopped).
    upgrade:   admission at (equivalent - margin) selects a larger budget, and the session is old enough.
    downgrade: admission at equivalent selects a smaller budget AND available RAM has fallen below the
               admission reserve + margin, only if a relaunch would still pass the start gate; otherwise
               keep and leave protection to the watchdog.
    """
    equivalent = available_gib + (engine_wset_gib or 0.0)
    base = {"current_gib": current_gib, "available_gib": round(available_gib, 2),
            "engine_wset_gib": engine_wset_gib, "equivalent_gib": round(equivalent, 2)}
    if engine_wset_gib is None:
        return {**base, "action": "keep", "target_gib": current_gib, "reason": "engine working set unknown"}
    now = admit_ram_budget(equivalent, context)
    up = admit_ram_budget(equivalent - margin_gib, context)
    if now["selected_gib"] is not None and now["selected_gib"] < current_gib:
        # equivalent omits the engine's shared-GPU backing and cache (~1.4 GiB measured live 2026-12-05:
        # admitted 6 GiB at 16.1 free, then equivalent 14.73 at 6.41 free), so it alone would downgrade a
        # freshly admitted, safe session. Downgrade only when the admission reserve is actually threatened.
        if available_gib >= ADMISSION_RESERVE_GIB + margin_gib:
            return {**base, "action": "keep", "target_gib": current_gib,
                    "reason": f"admission estimate lower, but {available_gib:.2f} GiB available is above "
                              f"reserve + margin ({ADMISSION_RESERVE_GIB + margin_gib} GiB)"}
        if equivalent >= min_start_gib + margin_gib:
            return {**base, "action": "downgrade", "target_gib": now["selected_gib"],
                    "reason": f"admission now selects {now['selected_gib']} GiB < {current_gib} GiB"}
        return {**base, "action": "keep", "target_gib": current_gib,
                "reason": "memory tighter but a relaunch might not pass the start gate; watchdog protects"}
    if now["selected_gib"] is None:
        return {**base, "action": "keep", "target_gib": current_gib,
                "reason": "no budget admissible now; watchdog protects the running session"}
    if up["selected_gib"] is not None and up["selected_gib"] > current_gib:
        if session_age_s < min_interval_s:
            return {**base, "action": "keep", "target_gib": current_gib,
                    "reason": f"upgrade to {up['selected_gib']} GiB possible but session younger than {min_interval_s} s"}
        return {**base, "action": "upgrade", "target_gib": up["selected_gib"],
                "reason": f"admission with {margin_gib} GiB hysteresis selects {up['selected_gib']} GiB > {current_gib} GiB"}
    return {**base, "action": "keep", "target_gib": current_gib, "reason": "current budget matches admission"}


def memory_accounting(admission, budget_gib, summary):
    """Split the session's RAM drop into the engine's own peak working set and everything else.
    system_drop = available at admission - minimum available; other = system_drop - engine peak."""
    if not admission or summary.get("min_available_gib") is None:
        return None
    eng = summary.get("engine", {})
    drop = admission["available_gib"] - summary["min_available_gib"]
    peak = eng.get("max_engine_peak_wset_gib")
    out = {"available_at_admission_gib": admission["available_gib"], "min_available_gib": round(summary["min_available_gib"], 3),
           "system_drop_gib": round(drop, 3), "predicted_peak_use_gib": admission.get("predicted_peak_use_gib"),
           "engine_peak_wset_gib": peak, "budget_gib": budget_gib}
    if peak is not None:
        out["engine_nonbudget_peak_gib"] = round(peak - (budget_gib or 0), 3)
        out["other_processes_and_cache_gib"] = round(drop - peak, 3)
    if admission.get("predicted_peak_use_gib") is not None:
        out["prediction_error_gib"] = round(drop - admission["predicted_peak_use_gib"], 3)
    return out


def top_writers(n=8):
    """Snapshot of cumulative process write bytes (logical, includes cached writes)."""
    rows = []
    for p in psutil.process_iter(["pid", "name"]):
        try:
            rows.append((p.info["pid"], p.info["name"], p.io_counters().write_bytes))
        except (psutil.Error, OSError):
            pass
    return {f"{pid}:{name}": wb for pid, name, wb in rows}


def writer_deltas(before, after, n=10):
    d = [(k, after[k] - before.get(k, 0)) for k in after]
    d.sort(key=lambda x: -x[1])
    return [{"process": k, "logical_write_mib": round(v / 2**20, 1)} for k, v in d[:n] if v > 0]


def write_atomic(path: Path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    os.replace(tmp, path)
