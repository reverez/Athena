"""Owned application smoke test: start a program, check it, close it, and touch nothing it did not start.

    python smoke.py [--expect running|exit0] [--settle S] [--grace S] [--timeout S] [--receipt FILE] -- COMMAND...

The command starts suspended, joins a new Windows job object and only then runs, so the program and every process
it starts belong to that job; a process cannot leave it (breakaway is not allowed). Ownership is job membership,
not a name or a PID: closing touches only job members. Cleanup asks first (WM_CLOSE to the members' top-level
windows), then ends the job (TerminateJobObject), and finally checks each recorded member by PID, creation time and
image path, so a reused PID is never mistaken for an owned process. Programs that a member asks another service to
start (COM, WMI, the task scheduler, an already running app instance) are not in the job and are never touched.

The receipt separates the program's verdict from the cleanup status. Exit status:
    0  the program met --expect and cleanup is confirmed
    1  the program did not meet --expect (or did not start) and cleanup is confirmed
    2  usage error
    3  cleanup is not confirmed, whatever the program did: unknown is not success
Standard library only, so it runs from any Python on the machine. See docs/runtime-interfaces.md.
"""
import argparse
import ctypes
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes

SCHEMA = "athena.owned-smoke/1"
EXIT_PASS, EXIT_APP_FAILED, EXIT_USAGE, EXIT_CLEANUP_UNCONFIRMED = 0, 1, 2, 3

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_ntdll = ctypes.WinDLL("ntdll")

CREATE_SUSPENDED = 0x4
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259
WM_CLOSE = 0x0010
JobObjectBasicAccountingInformation, JobObjectBasicProcessIdList, JobObjectExtendedLimitInformation = 1, 3, 9
JOB_LIMIT_PROCESS_MEMORY, JOB_LIMIT_ACTIVE_PROCESS, JOB_LIMIT_KILL_ON_JOB_CLOSE = 0x100, 0x8, 0x2000


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                  "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class BASIC_LIMIT(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class EXTENDED_LIMIT(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", BASIC_LIMIT), ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class ACCOUNTING(ctypes.Structure):
    _fields_ = [("TotalUserTime", ctypes.c_longlong), ("TotalKernelTime", ctypes.c_longlong),
                ("ThisPeriodTotalUserTime", ctypes.c_longlong), ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
                ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]


MAX_LISTED = 256
MAX_TIMEOUT_S = 120
MAX_GRACE_S = 15
MAX_MEMORY_MIB = 2048
MAX_PROCESS_COUNT = 32


class PID_LIST(ctypes.Structure):
    _fields_ = [("NumberOfAssignedProcesses", wintypes.DWORD), ("NumberOfProcessIdsInList", wintypes.DWORD),
                ("ProcessIdList", ctypes.c_size_t * MAX_LISTED)]


_k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_k32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                           ctypes.c_void_p]
_k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
_k32.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
_k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
_k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                            ctypes.POINTER(wintypes.DWORD)]
_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_u32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
_u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_u32.IsWindowVisible.argtypes = [wintypes.HWND]
_u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
_ntdll.NtResumeProcess.restype = ctypes.c_long


def _check(ok):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    return ok


class _Handle:
    def __init__(self, pid, access=PROCESS_QUERY_LIMITED_INFORMATION):
        self.value = _k32.OpenProcess(access, False, pid)

    def __enter__(self):
        return self.value

    def __exit__(self, *exc):
        if self.value:
            _k32.CloseHandle(self.value)


def _identity_of(handle, pid):
    created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
    _check(_k32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel),
                                ctypes.byref(user)))
    size = wintypes.DWORD(32768)
    image = ctypes.create_unicode_buffer(size.value)
    _check(_k32.QueryFullProcessImageNameW(handle, 0, image, ctypes.byref(size)))
    return {"pid": pid, "created": (created.dwHighDateTime << 32) | created.dwLowDateTime, "image": image.value}


def identity(pid):
    """{pid, created (FILETIME ticks), image} of a live process, or None if it cannot be opened or read."""
    with _Handle(pid) as handle:
        if not handle:
            return None
        try:
            return _identity_of(handle, pid)
        except OSError:
            return None


def still_running(record):
    """True only if a running process has the record's PID, creation time and image; None if that is unknown."""
    with _Handle(record["pid"]) as handle:
        if not handle:
            return False if ctypes.get_last_error() == 87 else None  # ERROR_INVALID_PARAMETER: no such process
        try:
            code = wintypes.DWORD()
            _check(_k32.GetExitCodeProcess(handle, ctypes.byref(code)))
            return code.value == STILL_ACTIVE and _identity_of(handle, record["pid"]) == record
        except OSError:
            return None


class Job:
    """A job object whose members are the only processes this run may close."""

    def __init__(self, memory_mib, max_processes):
        self.handle = _check(_k32.CreateJobObjectW(None, None))
        info = EXTENDED_LIMIT()
        info.BasicLimitInformation.LimitFlags = (JOB_LIMIT_PROCESS_MEMORY | JOB_LIMIT_ACTIVE_PROCESS
                                                 | JOB_LIMIT_KILL_ON_JOB_CLOSE)
        info.BasicLimitInformation.ActiveProcessLimit = max_processes
        info.ProcessMemoryLimit = memory_mib * 2**20
        try:
            _check(_k32.SetInformationJobObject(self.handle, JobObjectExtendedLimitInformation, ctypes.byref(info),
                                                ctypes.sizeof(info)))
        except OSError:
            self.close()
            raise

    def assign(self, process_handle):
        _check(_k32.AssignProcessToJobObject(self.handle, process_handle))

    def accounting(self):
        info = ACCOUNTING()
        _check(_k32.QueryInformationJobObject(self.handle, JobObjectBasicAccountingInformation, ctypes.byref(info),
                                              ctypes.sizeof(info), None))
        return {"active": info.ActiveProcesses, "total": info.TotalProcesses}

    def active(self):
        return self.accounting()["active"]

    def member_pids(self):
        listed = PID_LIST()
        _check(_k32.QueryInformationJobObject(self.handle, JobObjectBasicProcessIdList, ctypes.byref(listed),
                                              ctypes.sizeof(listed), None))
        return [int(listed.ProcessIdList[i]) for i in range(listed.NumberOfProcessIdsInList)]

    def contains(self, process_handle):
        inside = wintypes.BOOL()
        return bool(_k32.IsProcessInJob(process_handle, self.handle, ctypes.byref(inside))) and bool(inside.value)

    def identities(self):
        records = []
        for pid in self.member_pids():
            with _Handle(pid) as handle:
                if handle and self.contains(handle):
                    records.append(_identity_of(handle, pid))
        return records

    def terminate(self):
        return bool(_k32.TerminateJobObject(self.handle, 1))

    def close(self):
        if self.handle:
            _k32.CloseHandle(self.handle)  # kill-on-close: a last backstop for members still running
            self.handle = None


def _resume(process_handle):
    result = _ntdll.NtResumeProcess(process_handle)
    if result < 0:
        raise OSError(f"could not resume the owned process (NTSTATUS 0x{result & 0xffffffff:08x})")


def close_windows(job):
    """Post WM_CLOSE to the visible top-level windows of job members; returns how many were asked to close."""
    asked = []

    def visit(hwnd, _):
        pid = wintypes.DWORD()
        _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value and _u32.IsWindowVisible(hwnd):
            with _Handle(pid.value) as handle:
                if handle and job.contains(handle):
                    current = wintypes.DWORD()
                    _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(current))
                    if current.value == pid.value and _u32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
                        asked.append(pid.value)
        return True

    _u32.EnumWindows(_WNDENUMPROC(visit), 0)
    return len(asked)


def _wait_until(condition, seconds, step=0.1):
    deadline = time.monotonic() + seconds
    while True:
        if condition():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(step)


def _tail(path, limit=3000):
    try:
        with open(path, "rb") as stream:
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - 4 * limit))
            return stream.read().decode("utf-8", errors="replace")[-limit:]
    except OSError:
        return ""


def judge(expect, proc, job, settle, timeout):
    """The program's verdict, independent of cleanup."""
    if expect == "exit0":
        try:
            code = proc.wait(timeout)
        except subprocess.TimeoutExpired:
            return {"verdict": "fail", "reason": f"still running after {timeout} s", "root_returncode": None}
        return {"verdict": "pass" if code == 0 else "fail", "reason": f"exited with {code}", "root_returncode": code}
    _wait_until(lambda: job.active() == 0, settle)
    code = proc.poll()
    running = job.active() > 0
    if code not in (0, None):
        reason = f"launcher exited with {code}"
    elif running:
        reason = "running after settle" if code is None else "launcher exited with 0; its processes run"
    else:
        reason = f"exited with {code} before settle ended"
    return {"verdict": "pass" if running and code in (0, None) else "fail",
            "reason": reason, "root_returncode": code}


def cleanup(job, members, grace):
    """Close only job members: windows first, then the job itself, then check every recorded identity."""
    result = {"status": "unknown", "method": None, "windows_asked": 0, "remaining": [], "error": None}
    try:
        if job.active() == 0:
            result["method"] = "none-needed"
        else:
            result["windows_asked"] = close_windows(job)
            if result["windows_asked"] and _wait_until(lambda: job.active() == 0, grace):
                result["method"] = "graceful"
            else:
                result["method"] = "forced"
                if not job.terminate():
                    result["error"] = f"TerminateJobObject failed ({ctypes.get_last_error()})"
                _wait_until(lambda: job.active() == 0, 5)
        active = job.active()
    except OSError as exc:
        result["error"] = f"job query failed: {exc}"
        active = None
    states = [(record, still_running(record)) for record in members]
    result["remaining"] = [record for record, state in states if state is not False]
    if active == 0 and not result["remaining"]:
        result["status"] = "confirmed"
    elif (active or 0) > 0 or any(state is True for _, state in states):
        result["status"] = "not-confirmed"
    return result


def run(command, expect="running", settle=3.0, grace=5.0, timeout=60.0, memory_mib=2048, max_processes=32,
        log_path=None):
    if (not command or expect not in ("running", "exit0")
            or not all(math.isfinite(value) and 0 <= value <= limit
                       for value, limit in ((settle, MAX_TIMEOUT_S), (grace, MAX_GRACE_S), (timeout, MAX_TIMEOUT_S)))
            or not 1 <= memory_mib <= MAX_MEMORY_MIB or not 1 <= max_processes <= MAX_PROCESS_COUNT):
        raise ValueError("command, timing or resource limits are invalid")
    receipt = {"schema": SCHEMA, "command": list(command), "expect": expect, "settle_seconds": settle,
               "root": None, "processes": {"total_started": 0, "members": []}}
    own_log = log_path is None
    if own_log:
        fd, log_path = tempfile.mkstemp(prefix="owned-smoke-", suffix=".log")
        os.close(fd)
    job = proc = None
    assigned = False
    try:
        job = Job(memory_mib, max_processes)
        with open(log_path, "wb") as log:
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    creationflags=CREATE_SUSPENDED)
        # CPython's owned Windows process handle also backs Popen.kill()/wait(). Avoid a second PID lookup
        # between creating the suspended child, assigning it, and resuming it.
        handle = proc._handle
        receipt["root"] = _identity_of(handle, proc.pid)
        job.assign(handle)
        assigned = True
        _resume(handle)
        receipt["app"] = judge(expect, proc, job, settle, timeout)
    except (OSError, KeyboardInterrupt) as exc:
        why = "cancelled" if isinstance(exc, KeyboardInterrupt) else (
            f"could not start: {exc}" if proc is None else f"could not run or observe the owned program: {exc}")
        receipt["app"] = {"verdict": "fail", "reason": why, "root_returncode": proc.poll() if proc else None}
    finally:
        members = [receipt["root"]] if receipt["root"] else []
        ownership_error = None
        try:
            if proc is not None and not assigned:
                # The child may still be suspended outside the job. Stop it by the original handle.
                proc.kill()
                proc.wait(5)
        except (OSError, subprocess.TimeoutExpired) as exc:
            ownership_error = f"unassigned child exit could not be verified: {exc}"
        if job is None:
            receipt["cleanup"] = {"status": "confirmed", "method": "none-needed",
                                  "windows_asked": 0, "remaining": [], "error": None}
        else:
            try:
                members.extend(record for record in job.identities() if record not in members)
                receipt["processes"]["total_started"] = job.accounting()["total"]
            except OSError as exc:
                ownership_error = ownership_error or f"job membership could not be recorded: {exc}"
            finally:
                try:
                    receipt["cleanup"] = cleanup(job, members, grace)
                finally:
                    job.close()
        if proc is not None:
            try:
                proc.wait(5)
            except (OSError, subprocess.TimeoutExpired) as exc:
                ownership_error = ownership_error or f"owned launcher exit could not be verified: {exc}"
        receipt["processes"]["members"] = members
        if ownership_error:
            receipt["cleanup"].update(status="unknown", error=ownership_error)
    receipt["app"]["output_tail"] = _tail(log_path)
    if own_log:
        try:
            os.remove(log_path)
        except OSError:
            pass
    confirmed = receipt["cleanup"]["status"] == "confirmed"
    receipt["exit_code"] = (EXIT_CLEANUP_UNCONFIRMED if not confirmed
                            else EXIT_PASS if receipt["app"]["verdict"] == "pass" else EXIT_APP_FAILED)
    return receipt


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--expect", choices=("running", "exit0"), default="running",
                    help="running: still running after --settle (GUI or server); exit0: exits with 0 in --timeout")
    ap.add_argument("--settle", type=float, default=3.0)
    ap.add_argument("--grace", type=float, default=5.0, help="seconds to wait after WM_CLOSE before ending the job")
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--memory-mib", type=int, default=2048)
    ap.add_argument("--max-processes", type=int, default=32)
    ap.add_argument("--receipt", help="also write the JSON receipt to this file")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    try:
        receipt = run(command, args.expect, args.settle, args.grace, args.timeout, args.memory_mib, args.max_processes)
    except ValueError:
        ap.print_usage(sys.stderr)
        return EXIT_USAGE
    text = json.dumps(receipt, indent=2)
    if args.receipt:
        with open(args.receipt, "w", encoding="utf-8") as stream:
            stream.write(text + "\n")
    print(text)
    return receipt["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
