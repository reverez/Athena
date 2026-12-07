"""Bounded execution of verification commands inside a task workspace.

Each command runs in a Windows job object (memory cap, process-count cap, kill-on-close), with a
timeout, a credential-free environment, proxies pointed at a dead port (no network by default) and the
workspace as cwd. This bounds resources; it is NOT filesystem isolation, which is why tasks only ever
work on a disposable copy and the user reviews the patch before applying it.
"""
import ctypes
import os
import re
import subprocess
import time
from ctypes import wintypes

JOB_LIMIT_PROCESS_MEMORY = 0x100
JOB_LIMIT_ACTIVE_PROCESS = 0x8
JOB_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JobObjectExtendedLimitInformation = 9
JobObjectBasicAccountingInformation = 1
CREATE_SUSPENDED = 0x4  # start suspended so the process is in the job before it can spawn anything


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                  "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class BASIC(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class EXTENDED(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


class ACCOUNTING(ctypes.Structure):
    _fields_ = [(name, ctypes.c_longlong) for name in ("TotalUserTime", "TotalKernelTime", "PeriodUserTime",
                                                     "PeriodKernelTime")] + [
        (name, wintypes.DWORD) for name in ("PageFaults", "TotalProcesses", "ActiveProcesses", "TerminatedProcesses")]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_k32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                          ctypes.POINTER(wintypes.DWORD)]
_k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
_k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]

SECRET_ENV = re.compile(r"API_KEY|ACCESS_TOKEN|AUTH_TOKEN|SECRET|PASSWORD|CREDENTIAL|BASE_URL|OPENROUTER|NOUS_PORTAL"
                        r"|HERMES_|GITHUB_TOKEN|GH_TOKEN|AWS_|AZURE_", re.I)


def clean_env(extra=None, network=False):
    env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
    if not network:
        env.update(HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1",
                   NO_PROXY="")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(extra or {})
    return env


def _job(memory_mib, max_processes):
    job = _k32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    info = EXTENDED()
    info.BasicLimitInformation.LimitFlags = (JOB_LIMIT_PROCESS_MEMORY | JOB_LIMIT_ACTIVE_PROCESS
                                             | JOB_LIMIT_KILL_ON_JOB_CLOSE)
    info.BasicLimitInformation.ActiveProcessLimit = max_processes
    info.ProcessMemoryLimit = memory_mib * 2**20
    if not _k32.SetInformationJobObject(job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)):
        err = ctypes.get_last_error()
        _k32.CloseHandle(job)
        raise ctypes.WinError(err)
    return job


def _settle_job(job):
    info = ACCOUNTING()

    def active():
        if not _k32.QueryInformationJobObject(job, JobObjectBasicAccountingInformation, ctypes.byref(info),
                                             ctypes.sizeof(info), None):
            return None
        return info.ActiveProcesses

    remaining = active()
    if remaining == 0:
        return {"status": "empty", "ok": True}
    if remaining is None or not _k32.TerminateJobObject(job, 1):
        return {"status": "unverified", "ok": False}
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        remaining = active()
        if remaining == 0:
            return {"status": "terminated", "ok": True}
        if remaining is None:
            break
        time.sleep(0.05)
    return {"status": "unverified", "ok": False}


def run(command, cwd, timeout=120, memory_mib=2048, max_processes=16, network=False, log_path=None,
        cancelled=lambda: False, *, env=None, verify_cleanup=False):
    """Run a bounded command, optionally with an explicitly prepared environment."""
    job = _job(memory_mib, max_processes)
    out = open(log_path, "w", encoding="utf-8") if log_path else subprocess.DEVNULL
    t = time.monotonic()
    result = {"command": command, "timed_out": False, "cancelled": False}
    try:
        proc = subprocess.Popen(command, cwd=cwd, env=env if env is not None else clean_env(network=network),
                                stdout=out, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, creationflags=CREATE_SUSPENDED
                                | subprocess.CREATE_NO_WINDOW)
        handle = _k32.OpenProcess(0x1F0FFF, False, proc.pid)
        try:
            if not _k32.AssignProcessToJobObject(job, handle):
                proc.kill()
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            _k32.CloseHandle(handle)
        _resume(proc.pid)
        while proc.poll() is None:
            if time.monotonic() - t > timeout:
                result["timed_out"] = True
                break
            if cancelled():
                result["cancelled"] = True
                break
            time.sleep(0.2)
        result["returncode"] = proc.poll()
        if verify_cleanup:
            result["cleanup"] = _settle_job(job)
            if result["cleanup"]["ok"] and result["returncode"] is None:
                try:
                    proc.wait(timeout=0.2)  # reap after cleanup without replacing the original test status
                except subprocess.TimeoutExpired:
                    result["cleanup"] = {"status": "unverified", "ok": False}
    finally:
        _k32.CloseHandle(job)  # kill-on-close ends anything still running in the job
        if log_path:
            out.close()
    result["seconds"] = round(time.monotonic() - t, 2)
    if log_path:
        with open(log_path, "rb") as stream:
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - 12000))
            result["output_tail"] = stream.read().decode("utf-8", errors="replace")[-3000:]
    return result


def _resume(pid):
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    handle = _k32.OpenProcess(0x0800, False, pid)  # PROCESS_SUSPEND_RESUME
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        ntdll.NtResumeProcess(handle)
    finally:
        _k32.CloseHandle(handle)
