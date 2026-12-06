"""Offline regression tests for scripts/expert_cache_sim.py (issue #20, OPP-16).

Portable: standard library only, no engine, no model, no lease, temporary files. Covers:
  T1 trace format: round trip, rejection of malformed traces with the offending line
  T2 hand-checked LRU and Belady on a small sequence
  T3 Belady >= every cold demand policy (uniform sizes: a theorem under the flat demand model)
  T4 LRU and Belady are stack algorithms: the hit rate never falls as the budget grows
  T5 prefetching never reads fewer bytes in total than Belady's demand misses
  T6 deterministic replay: the same seed gives the same trace hash and the same results
  T7 byte accounting: misses x size = demand bytes; bypass when an expert exceeds the budget; per-layer quota
  T8 static pinning: preloaded keys never evicted, warm start flagged as not comparable to Belady
  T9 MoE-Infinity [layers][seq][topk] import
  T10 calibration gate (+-5 pp hit rate, +-20 % ms/token; missing evidence or an unbound live receipt fails) and analysis helpers
  T11 CLI: synth -> run writes a receipt labelled synthetic; a malformed trace exits 2
"""
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import expert_cache_sim as ecs  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="expert-cache-sim-test-"))
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def raises(fn, exc=ecs.TraceError, contains=None):
    try:
        fn()
    except exc as e:
        return contains is None or contains in str(e)
    return False


def seq_trace(keys, size=100, experts=8):
    """One layer, one expert per token: keys is a list of expert ids."""
    h = ecs.make_header(1, experts, 1, size, True, "test", "test")
    return ecs.Trace(h, [(t, 0, (e,), "decode") for t, e in enumerate(keys)])


def hits(trace, name, cap):
    pol, pf = ecs.build(name, trace)
    return ecs.simulate(trace, pol, cap, prefetch=pf)


# --------------------------------------------------------------------------- T1 trace format

small = ecs.synth_trace(layers=4, experts=32, topk=3, tokens=40, prefill_tokens=5, expert_bytes=1000, seed=3)
text = ecs.dump_trace(small)
back = ecs.parse_trace(text.splitlines())
check("T1 round trip keeps header and rows", back.header == small.header and back.rows == small.rows)
check("T1 synthetic traces are labelled synthetic", small.header["synthetic"] is True)
hdr = json.dumps(small.header)


def bad(*rows, header=hdr):
    return lambda: ecs.parse_trace([header] + [json.dumps(r) for r in rows])


check("T1 empty trace refused", raises(lambda: ecs.parse_trace([]), contains="no header"))
check("T1 header without rows refused", raises(lambda: ecs.parse_trace([hdr]), contains="no rows"))
check("T1 wrong format refused", raises(bad({"t": 0, "l": 0, "e": [1]}, header=json.dumps({"format": "x"})),
                                        contains="line 1"))
check("T1 layer out of range names the line", raises(bad({"t": 0, "l": 9, "e": [1]}), contains="line 2"))
check("T1 expert out of range refused", raises(bad({"t": 0, "l": 0, "e": [32]}), contains="expert id"))
check("T1 duplicate experts refused", raises(bad({"t": 0, "l": 0, "e": [1, 1]}), contains="duplicate"))
check("T1 decode row above topk refused", raises(bad({"t": 0, "l": 0, "e": [1, 2, 3, 4]}), contains="topk"))
check("T1 prefill row may hold a chunk union above topk",
      not raises(bad({"t": 0, "l": 0, "e": [1, 2, 3, 4], "p": "prefill"})))
check("T1 token index going backwards refused",
      raises(bad({"t": 2, "l": 0, "e": [1]}, {"t": 1, "l": 0, "e": [1]}), contains="backwards"))
check("T1 unknown phase refused", raises(bad({"t": 0, "l": 0, "e": [1], "p": "train"}), contains="phase"))
check("T1 invalid JSON names the line", raises(lambda: ecs.parse_trace([hdr, "{not json"]), contains="line 2"))
check("T1 per-layer expert_bytes must match layer count",
      raises(lambda: ecs.make_header(2, 4, 1, [10], True, "m", "s"), contains="per layer"))
check("T1 topk above expert count is rejected before sampling",
      raises(lambda: ecs.synth_trace(layers=1, experts=2, topk=3), contains="topk must not exceed"))

# --------------------------------------------------------------------------- T2 hand-checked

# A B A C B with room for 2: LRU hits A only (C evicts B, B evicts A); Belady keeps B (A is never used again).
A, B, C = 0, 1, 2
hand = seq_trace([A, B, A, C, B])
lru = hits(hand, "lru", 200)
bel = hits(hand, "belady", 200)
check("T2 LRU hand trace: 1 hit, 4 misses", lru["hits"] == 1 and lru["demand_bytes"] == 400, lru)
check("T2 Belady hand trace: 2 hits, 3 misses", bel["hits"] == 2 and bel["demand_bytes"] == 300, bel)
lfu = hits(seq_trace([A, A, B, C, A]), "lfu", 200)  # C evicts B (count 1), not A (count 2): A hits twice
check("T2 LFU keeps the frequent key", lfu["hits"] == 2, lfu)
decayed = ecs.DecayLFU(half_life_tokens=1)
decayed.insert((0, A), 0, 0, math.inf)
decayed.insert((0, B), 1, 1, math.inf)
decayed.hit((0, A), 2, 501, math.inf)
check("T2 the hit that rescales decay scores updates eviction order",
      decayed.score[(0, A)] == 1.0 and decayed.victim(set(), (0, C), None) == (0, B), decayed.score)

# --------------------------------------------------------------------------- T3/T4/T5 properties

traces = [ecs.synth_trace(layers=6, experts=64, topk=4, tokens=60, expert_bytes=1000, seed=s, task_seed=s % 3,
                          repeat_p=rp) for s, rp in ((0, 0.0), (1, 0.4), (2, 0.8))]
demand = ("lru", "lfu", "lfu-decay", "per-layer-lru")
bel_ok, stack_ok, pf_ok = True, True, True
d_bel, d_stack, d_pf = [], [], []
for i, tr in enumerate(traces):
    for slots in (4, 10, 40, 120):
        cap = slots * 1000
        b = hits(tr, "belady", cap)
        for name in demand:
            s = hits(tr, name, cap)
            if s["hits"] > b["hits"]:
                bel_ok = False
                d_bel.append(f"trace {i} {slots} slots: {name} {s['hits']} > belady {b['hits']}")
        for name in ("lru+prefetch-prev", "lru+prefetch-oracle"):
            s = hits(tr, name, cap)
            if s["demand_bytes"] + s["prefetch_bytes"] < b["demand_bytes"]:
                pf_ok = False
                d_pf.append(f"trace {i} {slots}: {name} reads less than belady")
    for name in ("lru", "belady"):
        prev = -1
        for slots in range(4, 200, 7):
            h = hits(tr, name, slots * 1000)["hits"]
            if h < prev:
                stack_ok = False
                d_stack.append(f"trace {i}: {name} hits fell at {slots} slots")
            prev = h
check("T3 Belady >= every cold demand policy at every budget", bel_ok, d_bel[:3])
check("T4 LRU and Belady hit counts never fall as the budget grows", stack_ok, d_stack[:3])
check("T5 prefetch total reads >= Belady demand misses", pf_ok, d_pf[:3])
oracle = hits(traces[1], "lru+prefetch-oracle", 120 * 1000)
check("T5 oracle prefetch: demand reads only before the first row is prefetched",
      oracle["demand_bytes"] <= traces[1].header["topk"] * 1000 and oracle["prefetch_used"] > 0, oracle)

# --------------------------------------------------------------------------- T6 determinism

p1, p2 = TMP / "a.jsonl", TMP / "b.jsonl"
ecs.write_trace(p1, ecs.synth_trace(layers=3, experts=16, topk=2, tokens=30, seed=7))
ecs.write_trace(p2, ecs.synth_trace(layers=3, experts=16, topk=2, tokens=30, seed=7))
check("T6 same seed -> identical trace bytes", ecs.sha256_file(p1) == ecs.sha256_file(p2))
p3 = TMP / "c.jsonl"
ecs.write_trace(p3, ecs.synth_trace(layers=3, experts=16, topk=2, tokens=30, seed=8))
check("T6 different seed -> different trace", ecs.sha256_file(p1) != ecs.sha256_file(p3))
t7 = ecs.load_trace(p1)
r1 = ecs.run_sweep(t7, ["lru", "belady"], [0.00002], 1e9, bootstrap=50, seed=1)
r2 = ecs.run_sweep(t7, ["lru", "belady"], [0.00002], 1e9, bootstrap=50, seed=1)
check("T6 same trace and seed -> identical sweep (incl. bootstrap)",
      json.dumps(r1, sort_keys=True, default=str) == json.dumps(r2, sort_keys=True, default=str))

# --------------------------------------------------------------------------- T7 byte accounting

tr = traces[2]
s = hits(tr, "lru", 20 * 1000)
misses = s["accesses"] - s["hits"]
check("T7 demand bytes = misses x expert size", s["demand_bytes"] == misses * 1000, s)
check("T7 bytes per token = demand bytes / tokens", math.isclose(s["demand_bytes_per_token"], s["demand_bytes"] / 60))
tiny = hits(tr, "lru", 999)
check("T7 expert larger than the budget is streamed (bypass), never cached",
      tiny["hits"] == 0 and tiny["bypass"] == tiny["accesses"], tiny)
check("T7 predicted ms = bytes / drive rate (+ compute)",
      math.isclose(ecs.predicted_ms_per_token(4e9, 4e9, 5.0), 1005.0))
mixed_h = ecs.make_header(2, 4, 1, [100, 300], False, "m", "s")
mixed = ecs.Trace(mixed_h, [(0, 0, (1,), "decode"), (0, 1, (1,), "decode"), (1, 0, (1,), "decode")])
ms = hits(mixed, "lru", 1000)
check("T7 per-layer sizes are charged per layer", ms["demand_bytes"] == 400 and ms["hits"] == 1, ms)
check("T7 mixed sizes are reported as non-uniform", not mixed.uniform_sizes and traces[0].uniform_sizes)
# per-layer quota: 2 layers x 1 slot each; a second expert in layer 0 must evict layer 0's, never layer 1's
pl_h = ecs.make_header(2, 4, 1, 100, True, "m", "s")
pl = ecs.Trace(pl_h, [(0, 0, (0,), "decode"), (0, 1, (0,), "decode"), (1, 0, (1,), "decode"),
                      (1, 1, (0,), "decode")])
pls = hits(pl, "per-layer-lru", 200)
check("T7 per-layer quota evicts inside the incoming key's layer", pls["hits"] == 1, pls)

# --------------------------------------------------------------------------- T8 static pinning

tr = traces[1]
counts = ecs.counts_of(tr)
pol = ecs.StaticLRU(counts, pin_fraction=0.5)
st = ecs.simulate(tr, pol, 20 * 1000)
check("T8 pinned set fills at most pin_fraction of the budget",
      0 < len(pol.pinned) * 1000 <= 10 * 1000 and st["preload_bytes"] == len(pol.pinned) * 1000, st)
check("T8 pinned keys are never offered for eviction", not (set(pol.order) & pol.pinned))
sw = ecs.run_sweep(tr, ["static+lru", "lru+prefetch-oracle", "lru", "belady"], [20 * 1000 / ecs.GIB], 1e9,
                   bootstrap=0)
gaps = sw["budgets"][0]["gap_to_belady"]
check("T8 warm-start and prefetch policies are excluded from the Belady gap",
      set(gaps) == {"lru"} and not sw["budgets"][0]["policies"]["static+lru"]["comparable_to_belady"], gaps)
check("T8 static label says when it profiled the evaluated trace itself",
      ecs.build("static+lru", tr)[0].name.startswith("static-self")
      and ecs.build("static+lru", tr, profile=counts)[0].name.startswith("static-profile"))

# --------------------------------------------------------------------------- T9 MoE-Infinity import

nested = [[[1, 2], [2, 3], [3, 1]], [[0, 4], [4, 0], [5, 0]]]  # [layers=2][seq=3][topk=2]
mi = ecs.from_moe_infinity(nested, experts=8, expert_bytes=50, model="m")
check("T9 import: token-major rows, layers inner",
      [r[:3] for r in mi.rows[:3]] == [(0, 0, (1, 2)), (0, 1, (0, 4)), (1, 0, (2, 3))] and len(mi.rows) == 6)
check("T9 imported trace is not labelled synthetic", mi.header["synthetic"] is False)
check("T9 ragged layers refused", raises(lambda: ecs.from_moe_infinity([[[1]], [[1], [2]]], 8, 50)))
check("T9 out-of-range expert refused", raises(lambda: ecs.from_moe_infinity([[[9]]], 8, 50)))

# --------------------------------------------------------------------------- T10 calibration and helpers

measured_header = ecs.make_header(1, 4, 1, 1024, False, "m", "strata-route-dump")
measured_trace = ecs.Trace(measured_header, [(0, 0, (0, 1, 2), "prefill"), (1, 0, (0,), "decode")])
BOUND = {"receipt_sha256": "a" * 64, "trace_sha256": "b" * 64}  # what load_live_receipt returns once verified
ok = ecs.calibrate(0.65, 0.60, 120.0, 100.0, trace=measured_trace, binding=BOUND)
check("T10 exactly 5 pp and 20 % off is usable", ok["ok"] and ok["use_for_decisions"], ok)
check("T10 hit rate 6 pp off -> not usable",
      not ecs.calibrate(0.66, 0.60, 100.0, 100.0, trace=measured_trace, binding=BOUND)["ok"])
check("T10 ms/token 25 % off -> not usable",
      not ecs.calibrate(0.60, 0.60, 125.0, 100.0, trace=measured_trace, binding=BOUND)["ok"])
check("T10 missing live ms/token -> not usable",
      not ecs.calibrate(0.60, 0.60, 100.0, None, trace=measured_trace, binding=BOUND)["ok"])
for label, metrics in (
    ("non-finite", (0.60, math.nan, 100.0, math.inf)),
    ("out of range", (1.01, 1.01, -1.0, -1.0)),
    ("missing simulated hit rate", (None, 0.60, 100.0, 100.0)),
):
    rejected = ecs.calibrate(*metrics, trace=measured_trace, binding=BOUND)
    check(f"T10 {label} metrics fail closed", not rejected["use_for_decisions"], rejected)
check("T10 a numeric match on a measured trace without a bound live receipt is not usable",
      not ecs.calibrate(0.60, 0.60, 100.0, 100.0, trace=measured_trace)["ok"]
      and not ecs.calibrate(0.60, 0.60, 100.0, 100.0, trace=measured_trace, binding={"receipt_sha256": "x"})["ok"])
check("T10 synthetic or imported trace cannot calibrate even with a numeric match",
      all(not ecs.calibrate(0.60, 0.60, 100.0, 100.0, trace=trace, binding=BOUND)["ok"] for trace in (small, mi)))
drafted = ecs.Trace(measured_header, measured_trace.rows + [(2, 0, (1,), "verify")])
check("T10 verify rows cannot qualify an undrafted decode comparison",
      not ecs.calibrate(0.60, 0.60, 100.0, 100.0, trace=drafted, binding=BOUND)["ok"])
g = ecs.gap_to_belady(0.72, 0.80)
check("T10 gap 10 % is not a lever; above is", not g["policy_is_lever"] and ecs.gap_to_belady(0.70, 0.80)[
    "policy_is_lever"], g)
check("T10 marginal pp per GiB", math.isclose(ecs.marginal_per_gib([(1, 0.5), (3, 0.6)])[0]["pp_per_gib"], 5.0))
same = ecs.synth_trace(layers=3, experts=64, topk=4, tokens=80, shared_fraction=1.0, task_seed=1, seed=1)
other = ecs.synth_trace(layers=3, experts=64, topk=4, tokens=80, shared_fraction=1.0, task_seed=2, seed=2)
diff = ecs.synth_trace(layers=3, experts=64, topk=4, tokens=80, shared_fraction=0.0, task_seed=2, seed=2)
j_same, j_diff = ecs.hot_set_jaccard(same, other, 20), ecs.hot_set_jaccard(same, diff, 20)
check("T10 hot-set overlap is higher when tasks share popularity", j_same > j_diff, (j_same, j_diff))
uh = ecs.make_header(1, 16, 2, 10, True, "m", "s")
ut = ecs.Trace(uh, [(0, 0, (1, 2), "decode"), (1, 0, (1, 2, 3, 4), "verify")])
check("T10 verify/decode union ratio", ecs.union_stats(ut)["verify_over_decode"] == 2.0)
ci = ecs.bootstrap_hit_rate({t: [10, t % 10, 0] for t in range(64)}, block_tokens=8, resamples=100)
check("T10 bootstrap interval brackets the point estimate", ci["low"] <= 0.45 <= ci["high"], ci)
check("T10 unknown policy name refused", raises(lambda: ecs.build("fifo", tr), ValueError))

# --------------------------------------------------------------------------- T11 CLI

exe = [sys.executable, "-B", str(HERE / "expert_cache_sim.py")]
lr = TMP / "live-receipt.json"


def live_receipt(trace_path, policy="lru", budget=1, hit=1, ms=10, **override):
    """Write an EXP-04 live decode measurement naming trace_path's SHA-256; returns the CLI flag pair."""
    body = {"kind": ecs.LIVE_RECEIPT_KIND, "trace_sha256": ecs.sha256_file(trace_path), "engine_policy": policy,
            "budget_gib": budget, "decode_hit_rate": hit, "decode_ms_per_token": ms, **override}
    lr.write_text(json.dumps(body), encoding="utf-8")
    return ["--live-receipt", str(lr)]

tp, rp = TMP / "cli.jsonl", TMP / "cli-receipt.json"
r = subprocess.run(exe + ["synth", "--out", str(tp), "--layers", "4", "--experts", "32", "--topk", "3",
                          "--tokens", "30"], capture_output=True, text=True)
check("T11 synth exits 0", r.returncode == 0, r.stderr[-300:])
r = subprocess.run(exe + ["run", "--trace", str(tp), "--out", str(rp), "--budgets-gib", "0.00001,0.00002",
                          "--bootstrap", "20"] + live_receipt(tp, budget=0.00001, hit=0.5, ms=1),
                   capture_output=True, text=True)
rec = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {}
check("T11 run exits 0 and writes a receipt", r.returncode == 0 and rec.get("tool_version") == ecs.TOOL_VERSION,
      r.stderr[-300:])
check("T11 receipt carries the trace hash and a SYNTHETIC warning",
      rec.get("trace", {}).get("sha256") == ecs.sha256_file(tp)
      and any("SYNTHETIC" in w for w in rec.get("warnings", [])))
check("T11 receipt carries a negative calibration verdict for a synthetic trace",
      rec.get("calibration", {}).get("use_for_decisions") is False)
measured_path = TMP / "measured-shape.jsonl"
ecs.write_trace(measured_path, measured_trace)
calibration_args = ["run", "--trace", str(measured_path), "--out", str(rp), "--budgets-gib", "1", "--bootstrap", "0",
                    "--compute-ms-per-token", "10"]
r = subprocess.run(exe + calibration_args + live_receipt(measured_path),
                   capture_output=True, text=True)
receipt = json.loads(rp.read_text(encoding="utf-8"))
decode_gate = receipt["calibration"]
overall = receipt["results"]["budgets"][0]["policies"]["lru"]
check("T11 calibration measures decode only and lets prefill warm the cache",
      r.returncode == 0 and decode_gate["use_for_decisions"] and decode_gate["scope"] == "decode"
      and decode_gate["sim_decode_tokens"] == 1 and decode_gate["sim_decode_hit_rate"] == 1.0
      and decode_gate["sim_decode_ms_per_token"] == 10.0
      and overall["hit_rate"] == 0.25 and overall["predicted_io_ms_per_token"] > 10.0
      and decode_gate["live_receipt"]["trace_sha256"] == ecs.sha256_file(measured_path)
      and decode_gate["live_receipt"]["receipt_sha256"] == ecs.sha256_file(lr), decode_gate)
# QA M2: live metrics must be bound to this exact trace file, not to header labels or free-floating numbers.
relabelled = TMP / "relabelled.jsonl"
ecs.write_trace(relabelled, ecs.Trace({**measured_header, "note": "relabelled"}, measured_trace.rows))
for label, flags in (
    ("a receipt for a different trace file", live_receipt(relabelled)),
    ("a receipt with the wrong kind", live_receipt(measured_path, kind="hand-typed")),
    ("a receipt with an upper-case foreign hash", live_receipt(measured_path, trace_sha256="F" * 64)),
):
    r = subprocess.run(exe + calibration_args + flags, capture_output=True, text=True)
    gate = json.loads(rp.read_text(encoding="utf-8"))["calibration"]
    check(f"T11 {label} cannot calibrate", r.returncode == 0 and not gate["use_for_decisions"]
          and gate["live_receipt"] is None, gate)
r = subprocess.run(exe + calibration_args + ["--live-hit-rate", "1", "--live-ms-per-token", "10"],
                   capture_output=True, text=True)
check("T11 bare live-metric flags are no longer accepted", r.returncode == 2, r.stderr[-300:])
for label, text in (("not JSON", "{"), ("missing keys", json.dumps({"kind": ecs.LIVE_RECEIPT_KIND}))):
    lr.write_text(text, encoding="utf-8")
    r = subprocess.run(exe + calibration_args + ["--live-receipt", str(lr)], capture_output=True, text=True)
    check(f"T11 malformed live receipt ({label}) exits 2", r.returncode == 2 and "live receipt" in r.stderr, r.stderr)
r = subprocess.run(exe + calibration_args + live_receipt(measured_path, budget=2), capture_output=True, text=True)
check("T11 live receipt budget outside the sweep is refused", r.returncode == 2 and "budget_gib" in r.stderr, r.stderr)
lr.write_text(json.dumps({"kind": ecs.LIVE_RECEIPT_KIND, "trace_sha256": ecs.sha256_file(measured_path),
                          "engine_policy": "lru", "budget_gib": 1, "decode_hit_rate": math.nan,
                          "decode_ms_per_token": 10}), encoding="utf-8")
r = subprocess.run(exe + calibration_args + ["--live-receipt", str(lr)], capture_output=True, text=True)
receipt = json.loads(rp.read_text(encoding="utf-8"))
check("T11 non-finite live values fail closed and leave a portable receipt",
      r.returncode == 0 and not receipt["calibration"]["use_for_decisions"]
      and receipt["calibration"]["live_metrics"]["decode_hit_rate"] == "nan"
      and receipt["args"]["live_receipt"] == lr.name, receipt.get("calibration"))
r = subprocess.run(exe + calibration_args + live_receipt(measured_path, policy="static+lru"),
                   capture_output=True, text=True)
receipt = json.loads(rp.read_text(encoding="utf-8"))
check("T11 a static self-profile cannot qualify for calibration",
      r.returncode == 0 and any("separate measured" in problem for problem in receipt["calibration"]["problems"]),
      receipt.get("calibration"))
rtext = rp.read_text(encoding="utf-8") if rp.exists() else ""
check("T11 receipt holds no local paths", rec.get("args", {}).get("trace") == "cli.jsonl"
      and json.dumps(str(TMP))[1:-1] not in rtext and str(TMP) not in rtext)
badp = TMP / "bad.jsonl"
badp.write_text('{"format": "nope"}\n', encoding="utf-8")
r = subprocess.run(exe + ["run", "--trace", str(badp)], capture_output=True, text=True)
check("T11 malformed trace exits 2 with a trace error", r.returncode == 2 and "trace error" in r.stderr, r.stderr)

# --------------------------------------------------------------------------- T12 integration validation

for key in ("version", "layers", "experts", "topk", "expert_bytes"):
    invalid_header = {**small.header, key: True}
    check(f"T12 boolean header {key} rejected", raises(lambda: ecs.validate_header(invalid_header)))
for key, value in (("t", False), ("l", False), ("e", [True])):
    row = {"t": 0, "l": 0, "e": [1], key: value}
    check(f"T12 boolean row {key} rejected", raises(bad(row)))
for bad_id in (True, 1.5, "1"):
    check(f"T12 importer refuses lossy expert id {bad_id!r}",
          raises(lambda: ecs.from_moe_infinity([[[bad_id]]], 8, 50)))
for kwargs in ({"tokens": 0}, {"prefill_tokens": 300}, {"zipf_s": math.nan},
               {"shared_fraction": 2}, {"repeat_p": -1}):
    check(f"T12 rejects invalid synthetic parameters {kwargs}", raises(lambda: ecs.synth_trace(**kwargs)))
check("T12 boolean metric cannot qualify as live evidence",
      not ecs.calibrate(1, True, 10, 10, trace=measured_trace, binding=BOUND)["ok"])
header2 = ecs.make_header(2, 4, 2, 1024, False, "m", "strata-route-dump")
valid_rows = [(t, l, (0, 1), "decode") for t in (1, 2) for l in (0, 1)]
for label, rows in (
    ("missing layer", valid_rows[:-1]),
    ("duplicate layer", valid_rows + [valid_rows[-1]]),
    ("short top-k", [(1, 0, (0,), "decode"), *valid_rows[1:]]),
    ("missing token", [(t * 2, l, e, phase) for t, l, e, phase in valid_rows]),
    ("mixed phase", [(1, 0, (0,), "prefill"), *valid_rows]),
    ("prefill after decode", valid_rows + [(3, 0, (0,), "prefill")]),
):
    verdict = ecs.calibrate(1, 1, 10, 10, trace=ecs.Trace(header2, rows), binding=BOUND)
    check(f"T12 incomplete decode evidence fails: {label}", not verdict["ok"], verdict)
check("T12 full contiguous decode trace can pass numerical gate",
      ecs.calibrate(1, 1, 10, 10, trace=ecs.Trace(header2, valid_rows), binding=BOUND)["ok"])

for policy in ("belady", "lru+prefetch-oracle", "lru+prefetch-prev"):
    r = subprocess.run(exe + calibration_args + live_receipt(measured_path, policy=policy),
                       capture_output=True, text=True)
    gate = json.loads(rp.read_text(encoding="utf-8"))["calibration"]
    check(f"T12 {policy} cannot calibrate a demand-only engine", r.returncode == 0 and not gate["ok"], gate)
for name, value in (("--budgets-gib", "1,1"), ("--budgets-gib", "2,1"), ("--budgets-gib", "nan"),
                    ("--budgets-gib", "-1"), ("--pin-fraction", "1.1"), ("--half-life", "0"),
                    ("--warmup-tokens", "100"), ("--bootstrap", "-1"), ("--policies", "lru,lru")):
    r = subprocess.run(exe + ["run", "--trace", str(measured_path), name, value], capture_output=True, text=True)
    check(f"T12 invalid CLI option {name} {value} refused", r.returncode == 2 and "trace error" in r.stderr, r.stderr)
profile_path = TMP / "profile-shape.jsonl"
ecs.write_trace(profile_path, ecs.Trace(header2, valid_rows))
r = subprocess.run(exe + calibration_args + ["--profile-trace", str(profile_path)] + live_receipt(measured_path),
                   capture_output=True, text=True)
check("T12 incompatible profile geometry refused before simulation", r.returncode == 2 and "geometry" in r.stderr, r.stderr)
profile_rows = [(0, 0, (1,), "decode")]
ecs.write_trace(profile_path, ecs.Trace({**measured_header, "model": "different-model"}, profile_rows))
r = subprocess.run(exe + calibration_args + ["--profile-trace", str(profile_path)]
                   + live_receipt(measured_path, policy="static+lru"), capture_output=True, text=True)
gate = json.loads(rp.read_text(encoding="utf-8"))["calibration"]
check("T12 different model profile cannot calibrate", r.returncode == 0 and not gate["ok"], gate)


# --------------------------------------------------------------------------- T13 exact-byte evidence binding
# Simulate replacement after the parse but before the sweep returns. The
# receipt must describe the original parsed data, never a later file version.
from unittest.mock import patch
import hashlib

binding_trace = TMP / "binding-trace.jsonl"
binding_profile = TMP / "binding-profile.jsonl"
binding_live = TMP / "binding-live.json"
binding_output = TMP / "binding-output.json"
# Use CRLF and a blank line to ensure the digest includes all original bytes.
trace_bytes = ecs.dump_trace(measured_trace).replace("\n", "\r\n").encode("utf-8") + b"\r\n"
profile_bytes = ecs.dump_trace(measured_trace).encode("utf-8")
binding_trace.write_bytes(trace_bytes)
binding_profile.write_bytes(profile_bytes)
parsed, pinned = ecs.load_trace_bound(binding_trace)
check("T13 raw CRLF and blank lines included in parsed trace digest",
      parsed.rows == measured_trace.rows and pinned == hashlib.sha256(trace_bytes).hexdigest())
original_sweep = ecs.run_sweep
replacement = b"replacement after parse"
replacement_sha = hashlib.sha256(replacement).hexdigest()
binding_live.write_text(json.dumps({"kind": "strata-decode-measurement", "trace_sha256": replacement_sha,
                                    "engine_policy": "lru", "budget_gib": 1,
                                    "decode_hit_rate": 1.0, "decode_ms_per_token": 10.0}), encoding="utf-8")

def replacing_sweep(*args, **kwargs):
    binding_trace.write_bytes(replacement)
    binding_profile.write_bytes(replacement)
    return original_sweep(*args, **kwargs)

with patch.object(ecs, "run_sweep", side_effect=replacing_sweep):
    rc = ecs.main(["run", "--trace", str(binding_trace), "--profile-trace", str(binding_profile),
                   "--out", str(binding_output), "--budgets-gib", "1", "--policies", "lru",
                   "--bootstrap", "0", "--live-receipt", str(binding_live)])
bound_result = json.loads(binding_output.read_text(encoding="utf-8"))
check("T13 CLI output hashes match bytes actually simulated despite path replacement",
      rc == 0 and bound_result["trace"]["sha256"] == hashlib.sha256(trace_bytes).hexdigest()
      and bound_result["profile_trace"]["sha256"] == hashlib.sha256(profile_bytes).hexdigest())
check("T13 replacement trace cannot qualify calibration",
      not bound_result["calibration"]["use_for_decisions"]
      and any("SHA-256" in p for p in bound_result["calibration"]["problems"]))

# A receipt changed after reading must still be hashed as the bytes parsed.
receipt_bytes = binding_live.read_bytes()
with patch.object(Path, "read_bytes", side_effect=lambda: receipt_bytes) as reader:
    bound_live = ecs.load_live_receipt(binding_live, replacement_sha)
check("T13 receipt binding hashes the one parsed read",
      reader.call_count == 1 and bound_live["binding"]["receipt_sha256"] == hashlib.sha256(receipt_bytes).hexdigest())

print(f"\n{'FAILED' if failures else 'OK'}: {len(failures)} failure(s)")
sys.exit(1 if failures else 0)
