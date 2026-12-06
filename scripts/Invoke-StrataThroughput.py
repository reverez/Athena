"""Run one local Strata arm with bounded startup, measurement and cleanup."""
import argparse
import ctypes
from ctypes import wintypes
import dataclasses
import datetime
import json
import os
import re
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent))
import resource_supervisor as rs  # noqa: E402

IDLE_WRITE_MIB_PER_MIN = 264.03  # experiments/idle-baseline-20261205-151642, system-wide, no inference


def cap_working_set(pid, gib):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.SetProcessWorkingSetSizeEx.argtypes = [
        wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD,
    ]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x0100, False, pid)  # PROCESS_SET_QUOTA
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        hard_max_enable = 0x0004
        if not kernel.SetProcessWorkingSetSizeEx(handle, 1 << 20, gib << 30, hard_max_enable):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(handle)


def _identity(proc):
    """Ownership record: (pid, create_time, name). Raises psutil.Error if unreadable."""
    return (proc.pid, proc.create_time(), proc.name())


def _still_ours(record):
    """Return a live Process only if pid, create time and name all still match the record.

    Windows reuses PIDs quickly (2026-12-05: a recorded python3.exe PID had become the Windows Update
    worker MoUsoCoreWorker by cleanup time). Anything unreadable or different is not ours."""
    pid, created, name = record
    try:
        proc = psutil.Process(pid)
        if proc.create_time() == created and proc.name() == name:
            return proc
    except psutil.Error:
        pass
    return None


def _port_free(port):
    try:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("off", "dflash2"))
    parser.add_argument("--context", type=int, default=4096)
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--working-set-gib", type=int, choices=range(6, 19))
    parser.add_argument("--expert-slots", type=int, choices=range(1, 2049), metavar="N")
    parser.add_argument("--repeats", type=int, choices=(1, 2), default=2)
    parser.add_argument("--suite", choices=("throughput", "hermes", "hermes-multifile", "retrieval", "repair", "primary", "primary-batch"), default="throughput")
    parser.add_argument("--task", default="parcel-ledger", help="benchmarks/multifile task id for --suite hermes-multifile")
    parser.add_argument("--records", type=int, action="append")
    parser.add_argument("--kv", choices=("int8", "q4_0", "k8v4"))
    parser.add_argument("--hermes-variant", choices=("terminal-only", "terminal-lean", "file-tools"), default="terminal-only")
    parser.add_argument("--prior")
    parser.add_argument("--batch-limit",type=int,choices=(1,2,3),default=2)
    parser.add_argument("--output-name")
    parser.add_argument("--engine-set", action="append", default=[], metavar="KEY=VALUE",
                        help="one engine flag (pool-workers=6) or STRATA_* variable, forwarded via strata launch --set")
    parser.add_argument("--tag", help="short label suffix naming the --engine-set arm")
    parser.add_argument("--ram-budget-gib", metavar="N|auto",
                        help="keep the N GiB of hottest experts page-locked in RAM (engine --resident-budget-gib); "
                             "the rest of the file tier is then read unbuffered. Measured 2026-12-03: ~4x faster "
                             "prefill on IQ3_XXS. Requires --working-set-gib >= N + 8. 'auto' picks the largest "
                             "tested budget (8/6/4/1) that free RAM admits and sets the working set to N + 8")
    parser.add_argument("--policy", type=Path, help="JSON overrides for resource_supervisor.Policy")
    parser.add_argument("--max-runtime-s", type=float, help="supervisor aborts the whole arm after this many seconds")
    args = parser.parse_args()
    admission = None
    if args.ram_budget_gib == "auto":
        admission = rs.admit_ram_budget(psutil.virtual_memory().available / 2**30, args.context)
        print("admission: " + json.dumps(admission), flush=True)
        if admission["selected_gib"] is None:
            raise SystemExit("Admission refused: " + admission["reason"])
        args.ram_budget_gib = admission["selected_gib"]
        if args.working_set_gib is None or args.working_set_gib < args.ram_budget_gib + 8:
            args.working_set_gib = args.ram_budget_gib + 8
    elif args.ram_budget_gib is not None:
        if not re.fullmatch(r"([1-9]|10)", args.ram_budget_gib):
            parser.error("--ram-budget-gib must be 1-10 or auto")
        args.ram_budget_gib = int(args.ram_budget_gib)
    if args.ram_budget_gib:
        if not args.working_set_gib or args.working_set_gib < args.ram_budget_gib + 8:
            parser.error("--ram-budget-gib N needs --working-set-gib of at least N + 8 so the locked copy is never trimmed")
        if any(item.startswith("resident-budget-gib=") for item in args.engine_set):
            parser.error("Give the RAM budget once")
    for item in args.engine_set:
        if not re.fullmatch(r"(STRATA_[A-Z0-9_]+|[a-z][a-z0-9-]+)=[A-Za-z0-9_.:,-]+", item):
            parser.error(f"Invalid --engine-set {item!r}")
    if args.engine_set and not (args.tag and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", args.tag)):
        parser.error("--engine-set requires a --tag of lowercase letters, digits and hyphens")
    if args.suite in ("primary", "primary-batch") and not args.prior:
        parser.error("Primary suite requires --prior")
    if args.output_name and not re.fullmatch(r"routed-[0-9]{8}-[0-9]{6}-primary",args.output_name):
        parser.error("Invalid routed output name")
    if args.hermes_variant != "terminal-only" and args.suite != "hermes":
        parser.error("--hermes-variant requires --suite hermes")
    root = Path(__file__).resolve().parents[1]
    runtime = root / "runtimes" / "strata-0.2.24"
    launch = [sys.executable, str(runtime / "control" / "strata.py"), "launch"]
    env = dict(os.environ, STRATA_COMPONENTS_DIR=str(runtime),
               STRATA_REQUIRE_SIGNED_COMPONENTS="1",
               LOCALAPPDATA=str(root / "config" / "strata-state" / "local-appdata"))
    context_label = f"{args.context // 1024}k" if args.context % 1024 == 0 else str(args.context)
    engine_log = Path(env["LOCALAPPDATA"]) / "Strata" / "launch" / f"iq3_xxs-{context_label}.engine.log"
    old_log_stamp = engine_log.stat().st_mtime_ns if engine_log.exists() else None
    server_log = Path(env["LOCALAPPDATA"]) / "Strata" / "runtime" / f"launch-iq3_xxs-{context_label}.server.log"
    old_server_stamp = server_log.stat().st_mtime_ns if server_log.exists() else None
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    label = f"strata-{args.mode}-{args.context}-{stamp}"
    if args.suite != "throughput":
        label += f"-{args.suite}"
    if args.suite == "hermes" and args.hermes_variant != "terminal-only":
        label += f"-{args.hermes_variant}"
    if args.suite == "hermes-multifile":
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", args.task):
            parser.error("invalid --task")
        label += f"-{args.task}"
    overrides = []
    if args.kv:
        overrides += ["--kv", args.kv]
        label += f"-{args.kv}"
    if args.expert_slots:
        label += f"-slots{args.expert_slots}"
        overrides += ["--set", f"expert-cache={args.expert_slots}"]
    if args.ram_budget_gib:
        overrides += ["--set", f"resident-budget-gib={args.ram_budget_gib}"]
        label += f"-ram{args.ram_budget_gib}"
    for item in args.engine_set:
        overrides += ["--set", item]
    if args.tag:
        label += f"-{args.tag}"
    logs = root / "experiments" / (args.output_name or label)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", args.port))
    running = [p.pid for p in psutil.process_iter(["name"]) if p.info["name"] in ("strata.exe", "inferssd-server.exe")]
    if running:
        raise SystemExit(f"Another engine is already running (pids {running}); not overlapping inference")
    if psutil.virtual_memory().available < 12 * 2**30:
        raise SystemExit("Less than 12 GiB RAM available before launch")
    sys.path.insert(0, str(root))
    from hermeslab import lease as lab_lease  # shared inference lease with hermeslab sessions
    try:
        lab_lease.acquire(f"bench:{label}", port=args.port)
    except lab_lease.LeaseBusy as e:
        raise SystemExit(f"Not overlapping inference: {e}")
    policy = rs.Policy.load(args.policy)
    if args.max_runtime_s:
        policy.max_runtime_s = args.max_runtime_s
    logs.mkdir()
    (logs / "arm.json").write_text(json.dumps({
        "mode": args.mode, "context": args.context, "suite": args.suite, "kv": args.kv,
        "working_set_gib": args.working_set_gib, "expert_slots": args.expert_slots,
        "ram_budget_gib": args.ram_budget_gib, "admission": admission,
        "engine_set": args.engine_set, "tag": args.tag, "launch_overrides": overrides,
        "task": args.task if args.suite == "hermes-multifile" else None}, indent=2), encoding="utf-8")
    disk_stages = []
    workers = {}  # pid -> (pid, create_time, name) ownership record
    capped = set()
    cleanup = {"terminated": [], "refused": [],
               "rule": "terminate only processes whose pid, create time and name match the record taken while they were our descendants"}
    process = None
    stopping = False
    minimum = psutil.virtual_memory().available
    sampler = rs.Sampler()
    writers0 = rs.top_writers()
    first = sampler.sample()
    sup_state = rs.State(started=first["time"], disk_write_bytes0=first["disk_write_bytes"])
    telemetry = (logs / "telemetry.jsonl").open("a", encoding="utf-8")
    telemetry.write(json.dumps({**first, "stage": "start", "level": "ok"}) + "\n")
    sup = {"samples": 1, "last": first["time"], "abort": None, "sampler_errors": 0,
           "max_gpu_temp_c": first.get("gpu_temp_c"), "max_page_write_mib_s": first.get("page_write_mib_s"),
           "max_commit_ratio": first.get("commit_ratio"), "engine": {}}
    meter = rs.EngineMeter()

    def supervise_tick(stage):
        """Sample about every 2 s, record JSONL telemetry and apply the pure policy."""
        now = time.monotonic()
        if now - sup["last"] < 2.0:
            return
        try:
            sample = sampler.sample()
        except Exception as e:  # noqa: BLE001 - fall back to RAM only, record the failure
            sup["sampler_errors"] += 1
            sample = {"time": now, "available_gib": psutil.virtual_memory().available / 2**30,
                      "sampler_error": repr(e)}
        sup["last"] = now
        sup["samples"] += 1
        try:  # engine-only accounting (owned strata.exe records); never disables supervision
            pids = [pid for pid, rec in workers.items() if rec[2] == "strata.exe" and _still_ours(rec) is not None]
            m = meter.read(pids)
            sample.update(m)
            for k, v in m.items():
                if k in ("engine_read_gib", "engine_write_gib"):
                    sup["engine"].setdefault(stage, {})[k] = v
                    sup["engine"][k] = v
                elif v is not None:
                    sup["engine"]["max_" + k] = max(sup["engine"].get("max_" + k, 0), v)
        except Exception as e:  # noqa: BLE001
            sample["engine_meter_error"] = repr(e)
        decision = rs.evaluate(sample, sup_state, policy)
        for key, field in (("max_gpu_temp_c", "gpu_temp_c"), ("max_page_write_mib_s", "page_write_mib_s"),
                           ("max_commit_ratio", "commit_ratio")):
            v = sample.get(field)
            if v is not None and (sup[key] is None or v > sup[key]):
                sup[key] = v
        telemetry.write(json.dumps({**sample, "stage": stage, "level": decision.level,
                                    "reasons": decision.reasons}) + "\n")
        telemetry.flush()
        if decision.level == "warn":
            print(f"supervisor warning ({stage}): {'; '.join(decision.reasons)}", flush=True)
        if decision.level == "abort":
            sup["abort"] = {"stage": stage, "reasons": decision.reasons, "utc": sample.get("utc")}
            raise RuntimeError("Supervisor abort: " + "; ".join(decision.reasons))

    def supervised(command, name, timeout):
        nonlocal process, minimum
        deadline = time.monotonic() + timeout
        low_since = None
        disk0, t0 = psutil.disk_io_counters(), time.monotonic()
        try:
            _run_stage(command, name, deadline, low_since, timeout)
        finally:
            disk1, t1 = psutil.disk_io_counters(), time.monotonic()
            disk_stages.append({"stage": name, "seconds": round(t1 - t0, 3),
                                "system_disk_read_gib": round((disk1.read_bytes - disk0.read_bytes) / 2**30, 3),
                                "system_disk_write_gib": round((disk1.write_bytes - disk0.write_bytes) / 2**30, 3),
                                "minimum_available_gib_run": round(minimum / 2**30, 2)})
            (logs / "disk-stages.json").write_text(json.dumps(
                {"scope": "system-wide psutil disk counters over each whole stage; includes all processes",
                 "stages": disk_stages}, indent=2), encoding="utf-8")

    def _run_stage(command, name, deadline, low_since, timeout):
        nonlocal process, minimum
        with (logs / f"{name}.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(command, env=env, cwd=runtime / "control",
                                       stdout=log, stderr=subprocess.STDOUT)
            parent = psutil.Process(process.pid)
            while process.poll() is None:
                owners = [parent] + [p for p in map(_still_ours, list(workers.values())) if p is not None]
                for owner in owners:
                    try:
                        children = owner.children(recursive=True)
                    except psutil.Error:
                        continue
                    for child in children:
                        try:
                            record = _identity(child)
                        except psutil.Error:
                            continue
                        workers.setdefault(child.pid, record)
                        if workers[child.pid] != record:
                            workers[child.pid] = record  # PID reused by a new descendant of ours
                        if args.working_set_gib and record not in capped and record[2] == "strata.exe":
                            cap_working_set(child.pid, args.working_set_gib)
                            capped.add(record)
                            print(f"{label}: capped engine working set at {args.working_set_gib} GiB", flush=True)
                now = time.monotonic()
                available = psutil.virtual_memory().available
                minimum = min(minimum, available)
                low_since = (low_since or now) if available < 2 * 2**30 else None
                if low_since is not None and now - low_since >= 6:
                    raise RuntimeError("Available RAM below 2 GiB for six seconds")
                supervise_tick(name)
                if now >= deadline:
                    raise TimeoutError(f"{name} exceeded {timeout} seconds")
                time.sleep(0.5)
            if process.returncode:
                raise RuntimeError(f"{name} exited {process.returncode}; see {logs}")

    def _write_supervisor_receipt():
        end = sampler.sample()
        telemetry.write(json.dumps({**end, "stage": "end"}) + "\n")
        telemetry.close()
        span = end["time"] - first["time"]
        written = (end["disk_write_bytes"] - first["disk_write_bytes"]) / 2**20
        leftover = [p.pid for p in psutil.process_iter(["name"]) if p.info["name"] == "strata.exe"]
        rs.write_atomic(logs / "supervisor.json", {
            "policy": dataclasses.asdict(policy), "admission": admission,
            "note": "policy limits are lab investigation limits, not manufacturer-certified thresholds",
            "seconds": round(span, 1), "samples": sup["samples"], "sampler_errors": sup["sampler_errors"],
            "abort": sup["abort"], "warnings": sup_state.warnings,
            "system_write_gib": round(written / 1024, 3),
            "system_write_mib_per_min": round(written / span * 60, 1) if span else None,
            "idle_write_mib_per_min_reference": IDLE_WRITE_MIB_PER_MIN,
            "system_read_gib": round((end["disk_read_bytes"] - first["disk_read_bytes"]) / 2**30, 3),
            "minimum_available_gib": round(minimum / 2**30, 2),
            "max_gpu_temp_c": sup["max_gpu_temp_c"], "max_page_write_mib_s": sup["max_page_write_mib_s"],
            "max_commit_ratio": sup["max_commit_ratio"], "engine": sup["engine"],
            "memory_accounting": rs.memory_accounting(admission or {"available_gib": round(first["available_gib"], 2)},
                                                      args.ram_budget_gib or 0,
                                                      {"min_available_gib": minimum / 2**30, "engine": sup["engine"]}),
            "owned_pids": sorted(workers), "cleanup": cleanup, "strata_processes_after_cleanup": leftover,
            "port_free_after_cleanup": _port_free(args.port),
            "unavailable_sensors": rs.Sampler.UNAVAILABLE,
            "top_logical_writers": rs.writer_deltas(writers0, rs.top_writers(), 12),
            "writer_scope": "per-process logical write bytes (includes cached/coalesced writes, not physical)"})

    try:
        supervised(launch + [
            "--model-path", str(root / "models" / "qwen-flash-next" / "IQ3_XXS"),
            "--model", "iq3_xxs", "--data-dir", str(root / "models"),
            "--context", str(args.context), "--vision", "off", "--mtp", "off",
            "--drafting", args.mode, "--parallel", "1", "--tune", "skip",
            "--access", "local", "--port", str(args.port), "--gpu", "0",
            "--set", "conversation-cache-mib=0",
            "--no-tui", "--output", "json", "--yes",
        ] + overrides, "launch", 420)
        stopping = True
        if args.suite == "hermes":
            supervised([sys.executable, str(root / "scripts" / "Test-QwenHermesTask.py"),
                        "--port", str(args.port), "--context", str(args.context),
                        "--output", str(logs), "--variant", args.hermes_variant], "hermes", 1500)
        elif args.suite == "hermes-multifile":
            supervised([sys.executable, str(root / "scripts" / "Test-HermesMultiFileTask.py"),
                        "--port", str(args.port), "--context", str(args.context),
                        "--output", str(logs), "--task", args.task], "hermes-multifile", 2100)
        elif args.suite == "repair":
            supervised([sys.executable, str(root / "scripts" / "Test-DeterministicRepair.py"), "--port", str(args.port), "--output", str(logs)], "repair", 210)
        elif args.suite == "primary":
            supervised([sys.executable, str(root / "scripts" / "Resume-RiefPrimary.py"), "--port", str(args.port), "--prior", args.prior, "--output", str(logs)], "primary", 270)
        elif args.suite == "primary-batch":
            supervised([sys.executable, str(root / "scripts" / "Resume-RiefPrimaryBatch.py"), "--port", str(args.port), "--prior", args.prior, "--output", str(logs), "--limit", str(args.batch_limit)], "primary-batch", 190*args.batch_limit+15)
        elif args.suite == "retrieval":
            for records in args.records or [700]:
                supervised(["pwsh", "-NoProfile", "-File", str(root / "scripts" / "Test-RiefRetrieval.ps1"),
                            "-Port", str(args.port), "-Records", str(records),
                            "-TimeoutSec", "2700", "-ExactAnswer"], f"retrieval-{records}", 2730)
        else:
            for run, tokens in enumerate((128,) + (1024,) * args.repeats, 1):
                supervised([sys.executable, str(root / "scripts" / "Test-LabThroughput.py"),
                            "--port", str(args.port), "--tokens", str(tokens),
                            "--timeout", "330", "--label", f"{label}-{run}"],
                           f"request-{run}-{tokens}", 340)
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
        try:
            if stopping:
                with (logs / "stop.log").open("w", encoding="utf-8") as log:
                    subprocess.run(launch + ["--stop", "--port", str(args.port), "--no-tui"],
                                   env=env, stdout=log, stderr=subprocess.STDOUT, timeout=20)
        finally:
            live = []
            for record in reversed(list(workers.values())):
                child = _still_ours(record)
                if child is None:
                    continue  # exited, or its PID now belongs to an unrelated process: never touch it
                try:
                    child.terminate()
                    live.append(child)
                    cleanup["terminated"].append(record[0])
                except psutil.Error as e:
                    cleanup["refused"].append({"pid": record[0], "name": record[2], "error": repr(e)})
            psutil.wait_procs(live, timeout=5)
            if engine_log.exists() and engine_log.stat().st_mtime_ns != old_log_stamp:
                shutil.copyfile(engine_log, logs / "engine.log")
            if server_log.exists() and server_log.stat().st_mtime_ns != old_server_stamp:
                shutil.copyfile(server_log, logs / "server.log")
            try:
                _write_supervisor_receipt()
            except Exception as e:  # noqa: BLE001 - never mask the run's own outcome
                print(f"supervisor receipt failed: {e!r}", flush=True)
            print(f"{logs} | minimum available RAM: {minimum / 2**30:.2f} GiB", flush=True)
            lab_lease.release()


if __name__ == "__main__":
    main()

