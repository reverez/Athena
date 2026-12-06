"""Simulated-telemetry tests for resource_supervisor (no inference, no hardware queries)."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import resource_supervisor as rs  # noqa: E402

GiB = rs.GiB
P = rs.Policy()
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        failures.append(name)


def base(t, **kw):
    s = {"time": t, "available_gib": 10.0, "commit_ratio": 0.5, "disk_write_bytes": 0,
         "page_write_mib_s": 0.0, "gpu_temp_c": 50.0, "free_disk_gib": 200.0}
    s.update(kw)
    return s


# healthy
st = rs.State(started=0.0, disk_write_bytes0=0)
d = rs.evaluate(base(1), st, P)
check("healthy sample is ok", d.level == "ok", d)

# low memory warn (above abort, below warn)
st = rs.State(started=0.0, disk_write_bytes0=0)
d = rs.evaluate(base(1, available_gib=2.5), st, P)
check("RAM 2.5 GiB warns", d.level == "warn", d)

# low memory grace then abort
st = rs.State(started=0.0, disk_write_bytes0=0)
d1 = rs.evaluate(base(1, available_gib=1.5), st, P)
d2 = rs.evaluate(base(4, available_gib=1.5), st, P)
d3 = rs.evaluate(base(7.5, available_gib=1.5), st, P)
check("RAM below abort: grace warns first", d1.level == "warn" and d2.level == "warn", (d1, d2))
check("RAM below abort for >=6 s aborts", d3.level == "abort", d3)

# recovery resets grace
st = rs.State(started=0.0, disk_write_bytes0=0)
rs.evaluate(base(1, available_gib=1.5), st, P)
rs.evaluate(base(4, available_gib=5.0), st, P)
d = rs.evaluate(base(8, available_gib=1.5), st, P)
check("RAM recovery resets the grace timer", d.level == "warn" and st.low_since == 8, (d, st.low_since))

# missing sensors
st = rs.State(started=0.0, disk_write_bytes0=None)
d = rs.evaluate({"time": 1, "available_gib": 10.0}, st, P)
check("missing optional sensors do not abort", d.level == "ok", d)
d = rs.evaluate({"time": 2, "available_gib": None}, st, P)
check("unreadable RAM aborts", d.level == "abort", d)

# commit
st = rs.State(started=0.0, disk_write_bytes0=0)
check("commit 92% warns", rs.evaluate(base(1, commit_ratio=0.92), st, P).level == "warn")
check("commit 98% aborts", rs.evaluate(base(2, commit_ratio=0.98), st, P).level == "abort")

# write budget
st = rs.State(started=0.0, disk_write_bytes0=100)
check("5 GiB session writes warns", rs.evaluate(base(1, disk_write_bytes=100 + 5 * GiB), st, P).level == "warn")
check("13 GiB session writes aborts", rs.evaluate(base(2, disk_write_bytes=100 + 13 * GiB), st, P).level == "abort")

# paging
st = rs.State(started=0.0, disk_write_bytes0=0)
check("page writes 100 MiB/s warns", rs.evaluate(base(1, page_write_mib_s=100.0), st, P).level == "warn")

# GPU temperature
st = rs.State(started=0.0, disk_write_bytes0=0)
check("GPU 85 C warns", rs.evaluate(base(1, gpu_temp_c=85.0), st, P).level == "warn")
check("GPU 91 C aborts", rs.evaluate(base(2, gpu_temp_c=91.0), st, P).level == "abort")

# free disk
st = rs.State(started=0.0, disk_write_bytes0=0)
check("free disk 10 GiB aborts", rs.evaluate(base(1, free_disk_gib=10.0), st, P).level == "abort")

# stale telemetry
st = rs.State(started=0.0, disk_write_bytes0=0)
rs.evaluate(base(1), st, P)
d = rs.evaluate(base(30), st, P)
check("29 s telemetry gap aborts", d.level == "abort" and "stale" in d.reasons[0], d)

# max runtime
pol = rs.Policy(max_runtime_s=60)
st = rs.State(started=0.0, disk_write_bytes0=0)
check("within max runtime ok", rs.evaluate(base(50), st, pol).level == "ok")
check("beyond max runtime aborts", rs.evaluate(base(61), st, pol).level == "abort")

# abort carries warnings too
st = rs.State(started=0.0, disk_write_bytes0=0)
d = rs.evaluate(base(1, gpu_temp_c=91.0, available_gib=2.5), st, P)
check("abort lists warnings as well", d.level == "abort" and len(d.reasons) == 2, d)

# policy load
with tempfile.TemporaryDirectory() as td:
    p = Path(td) / "policy.json"
    p.write_text(json.dumps({"gpu_temp_abort_c": 88}), encoding="utf-8")
    check("policy override loads", rs.Policy.load(p).gpu_temp_abort_c == 88)
    check("missing policy file gives defaults", rs.Policy.load(Path(td) / "nope.json") == rs.Policy())

    # atomic receipt
    out = Path(td) / "receipt.json"
    rs.write_atomic(out, {"a": 1})
    check("atomic receipt written, no tmp left", json.loads(out.read_text()) == {"a": 1}
          and not out.with_suffix(".json.tmp").exists())

# admission
a = rs.admit_ram_budget(20.0, 65536)
check("20 GiB free -> 8 GiB budget", a["selected_gib"] == 8, a)
a = rs.admit_ram_budget(15.0, 4096)
check("15 GiB free at 4K -> 6 GiB budget", a["selected_gib"] == 6, a)
a = rs.admit_ram_budget(15.0, 65536)
check("15 GiB free at 64K -> 4 GiB budget (6 GiB 64K overhead)", a["selected_gib"] == 4, a)
a = rs.admit_ram_budget(16.4, 65536)
check("16.4 GiB free at 64K -> 6 GiB budget", a["selected_gib"] == 6, a)
a = rs.admit_ram_budget(13.5, 65536)
check("13.5 GiB free at 64K -> 4 GiB budget", a["selected_gib"] == 4, a)
a = rs.admit_ram_budget(10.0, 4096)
check("10 GiB free -> 1 GiB budget", a["selected_gib"] == 1, a)
a = rs.admit_ram_budget(9.0, 4096)
check("9 GiB free -> refused", a["selected_gib"] is None and "refusing" in a["reason"], a)
a = rs.admit_ram_budget(20.0, 4096, requested=6)
check("explicit request is a ceiling", a["selected_gib"] == 6, a)
a = rs.admit_ram_budget(13.0, 4096, requested=6)
check("explicit request steps down when RAM is short", a["selected_gib"] == 4, a)
check("admission predicted min available >= reserve",
      all(rs.admit_ram_budget(x, 65536).get("predicted_min_available_gib", 99) >= rs.ADMISSION_RESERVE_GIB
          for x in (9.5, 11, 13.2, 16, 25)))

# re-admission at step boundaries (relaunch decisions; pure)
d = rs.readmit(1, 10.9, 3.8, 65536, 1800)
check("1 GiB session, 14.7 GiB equivalent -> upgrade to 4 GiB", d["action"] == "upgrade" and d["target_gib"] == 4, d)
d = rs.readmit(1, 10.9, 3.8, 65536, 60)
check("young session does not relaunch for an upgrade", d["action"] == "keep" and "younger" in d["reason"], d)
d = rs.readmit(1, 10.2, 3.8, 65536, 1800)
check("hysteresis: 14.0 equivalent (13.0 with margin) keeps 1 GiB", d["action"] == "keep", d)
d = rs.readmit(4, 12.5, 7.0, 65536, 1800)
check("19.5 GiB equivalent -> upgrade 4 -> 8", d["action"] == "upgrade" and d["target_gib"] == 8, d)
d = rs.readmit(6, 4.2, 9.5, 65536, 60)
check("memory got tighter -> downgrade 6 -> 4 even for a young session", d["action"] == "downgrade" and d["target_gib"] == 4, d)
d = rs.readmit(6, 6.41, 8.326, 65536, 60)
check("live 2026-12-05: fresh 6 GiB session with 6.4 GiB free is kept (no relaunch flap)",
      d["action"] == "keep" and "above reserve" in d["reason"], d)
d = rs.readmit(4, 3.0, 8.0, 65536, 1800)
check("tighter but a relaunch might fail the start gate -> keep (watchdog protects)",
      d["action"] == "keep" and "start gate" in d["reason"], d)
d = rs.readmit(4, 2.0, 7.0, 65536, 1800)
check("nothing admissible -> keep, never relaunch into a refusal", d["action"] == "keep", d)
d = rs.readmit(4, 10.0, None, 65536, 1800)
check("unknown engine footprint -> keep", d["action"] == "keep", d)
check("re-admission never targets an untested budget",
      all(rs.readmit(b, x, w, 65536, 9999)["target_gib"] in rs.TESTED_BUDGETS_GIB
          for b in rs.TESTED_BUDGETS_GIB for x in (3, 8, 12, 16, 24) for w in (3, 6, 12)))

# memory accounting split
acc = rs.memory_accounting({"available_gib": 13.3, "predicted_peak_use_gib": 7.0}, 1,
                           {"min_available_gib": 4.3, "engine": {"max_engine_peak_wset_gib": 4.1}})
check("accounting splits the drop into engine and everything else",
      acc["system_drop_gib"] == 9.0 and acc["engine_nonbudget_peak_gib"] == 3.1
      and acc["other_processes_and_cache_gib"] == 4.9 and acc["prediction_error_gib"] == 2.0, acc)
check("accounting without admission is None", rs.memory_accounting(None, None, {"min_available_gib": 3}) is None)

# writer deltas
w = rs.writer_deltas({"1:a": 10, "2:b": 0}, {"1:a": 10 + 5 * 2**20, "2:b": 2**20, "3:c": 0})
check("writer deltas sorted, zero dropped", [r["process"] for r in w] == ["1:a", "2:b"], w)

print("\nALL PASSED" if not failures else f"\n{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
