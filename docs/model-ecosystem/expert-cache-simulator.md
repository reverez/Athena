# Offline expert-cache simulator (OPP-16, EXP-04 step 2)

Status: **tool implemented and tested offline; not calibrated.** GitHub issue #20. No real routing trace exists
yet, so no result from this tool is evidence about Flash-Next, Qwen3.6 or any other model. Until a live run passes
the calibration gate below, the simulator is **not used for decisions**.

Tool: [`scripts/expert_cache_sim.py`](../../scripts/expert_cache_sim.py). Tests:
[`scripts/Test-ExpertCacheSim.py`](../../scripts/Test-ExpertCacheSim.py) (portable, in CI). Design source:
[R03](../research/architecture-optimisation/inference/ssd-inference-and-expert-caching.md#3-r03-expert-caching-and-offline-trace-replay),
[OPP-16 and OPP-17](../research/architecture-optimisation/implementation/opportunity-register.md),
[EXP-04](../research/architecture-optimisation/implementation/experimental-protocols.md).

## Why

A live cache A/B costs a supervised engine run of 10–40 minutes under the lease. The simulator instead replays a
routing trace against cache policies and RAM budgets in seconds, with no engine. Only the policies it shows to
be promising then need a live arm. The simulator answers R03's three questions:

1. How far the engine's policy is from the optimum.
2. The hit rate gained per extra GiB of RAM.
3. Whether the hot set of experts is stable across tasks.

## Reuse

The trace layout and policy set follow MoE-Infinity's `benchmarks/cache_simulator` (Apache-2.0: `[layers, seq,
topk]` traces; LRU, LFU, Belady and oracle prefetch). The policies here are re-implemented from their textbook
definitions in pure standard-library Python, without copying the upstream code. That avoids the torch and numpy
dependency, which CI does not have and which would need approval to install. MoE-Infinity traces can be imported
with `import-moe-infinity` (convert a `.pt` file with `tensor.tolist()` outside CI).

## Trace format (`athena-expert-trace`, version 1, JSONL)

Line 1 is the header; every following line is one row, meaning one token at one layer.

```json
{"format": "athena-expert-trace", "version": 1, "model": "...", "source": "synth|moe-infinity|strata-route-dump",
 "layers": 48, "experts": 512, "topk": 10, "expert_bytes": 1749674, "synthetic": false, "meta": {}}
{"t": 0, "l": 0, "e": [17, 301, 4, 88, 9, 412, 250, 33, 7, 129], "p": "decode"}
```

| Field | Meaning |
|---|---|
| `expert_bytes` | Bytes of one routed expert: one integer, or a list with one integer per layer (mixed quantisation). |
| `p` | Phase: `prefill`, `decode` or `verify`. A `prefill` or `verify` row may hold the union of experts over a chunk; a `decode` row holds at most `topk`. |
| `t` | Token index; it must never decrease. |

The loader refuses a malformed trace and names the offending line: wrong header, an index out of range,
duplicate experts, a decode row above `topk`, or invalid JSON. The CLI exits 2 on a malformed trace.

## Model and its assumptions

- **Cache entry:** one routed expert of one layer.
- **Access order:** accesses form one flat demand sequence in row order. A miss reads the expert from the drive
  and inserts it. Only the incoming expert is protected from eviction.
- **Optimum:** with uniform expert sizes, Belady (evict the furthest next use) is the optimal demand policy. The
  tests check this as a property. With mixed sizes, Belady is only a heuristic and the receipt says so.
- **Gap to Belady:** reported only for cold-start demand policies. A preloaded (warm) static policy or a
  prefetching policy reads bytes outside the demand stream, so its gap is marked not comparable.
- **Prefetch:** bytes are reported separately as `prefetch_bytes`. Whether they overlap compute depends on the
  engine.
- **`predicted_io_ms_per_token`:** demand bytes per token divided by the drive rate. The default drive rate is
  4.375 GB/s, the profiled models drive in
  [`qwen-profile-estimate-13gib.json`](../../experiments/qwen-profile-estimate-13gib.json). An optional
  `--compute-ms-per-token` adds compute time. This is the I/O term only.
- **Not modelled:**
  - the OS page cache;
  - VRAM as a separate tier;
  - the dense and attention weights;
  - queueing on the drive;
  - CPU/GPU contention;
  - Strata's two-tier (static plus adaptive) placement in detail. `static+lru` is the closest stand-in.
- **Confidence intervals:** a moving-block bootstrap over tokens (16-token blocks). It describes sampling
  variability within one trace, not variability across prompts or tasks; those need more traces.

## Policies

| Name | Policy |
|---|---|
| `lru` | Least recently used. |
| `lfu` | Least frequently used, counting only while resident. |
| `lfu-decay` | Exponentially decayed LFU, half-life in tokens. Similar to Strata's `--adapt-decay` idea. |
| `per-layer-lru` | Equal byte quota per layer (Palm-Infra style). |
| `static+lru` | The most frequent experts of a profile trace pinned in `--pin-fraction` of the budget, plus an LRU tail. Without `--profile-trace` it profiles the evaluated trace itself, which is optimistic and is labelled `static-self`. |
| `lru+prefetch-prev` | LRU, plus prefetching the next row's layer from the previous token's experts at that layer. |
| `lru+prefetch-oracle` | LRU, plus prefetching the next row's true experts. An upper bound on what any prefetch can achieve. |
| `belady` | Optimal bound for cold-start demand policies. |

**Outputs per budget and policy:**
- hit rate and its 95 % interval;
- demand and prefetch bytes per token;
- predicted I/O ms per token;
- per-phase hit rate;
- gap to Belady, with R03's rule: **within 10 % means cache policy is not the lever**.

**Outputs per policy:** marginal hit rate in percentage points per GiB.

**Per trace:** distinct experts per row by phase. The verify/decode ratio is the OPP-17 measurement.

**With `--profile-trace`:** the hot-set Jaccard overlap between the profile trace and the evaluated trace.

## Calibration gate (EXP-04 acceptance)

`run --live-hit-rate H --live-ms-per-token M --live-budget-gib B --engine-policy P` compares the simulated policy
`P` at budget `B` with the live run. The simulator is usable for decisions only if both hold:
- the hit rates are within **±5 percentage points**;
- the predicted ms/token is within **±20 %** of the measured value.

A missing live value fails the gate, because missing evidence is a failure. The existing cache-trial receipts
([`qwen-cachetrial.json`](../../experiments/qwen-cachetrial.json)) hold request timings and KV prompt-cache
counts only. They contain no expert hit rate, so nothing on record can calibrate the simulator yet.

## Synthetic demonstration (method check only)

Receipt: [`experiments/expert-cache-sim-synthetic-20261206/summary.json`](../../experiments/expert-cache-sim-synthetic-20261206/summary.json).

**Inputs:**
- Two synthetic "tasks", each 256 tokens long, on Flash-Next geometry: 48 layers × 512 experts, top-10,
  about 1.75 MB per expert (from [`config/qwen-shard-1-header.json`](../../config/qwen-shard-1-header.json)
  and the profile estimate).
- The static set was profiled on task A and evaluated on task B, with 32 warm-up tokens.
- The routing is a Zipf mixture with temporal reuse. **It is not a measured routing distribution.**

Reproduce (trace hashes are in the receipt):

```powershell
python -B scripts/expert_cache_sim.py synth --out task-a.jsonl --tokens 256 --task-seed 1 --seed 1
python -B scripts/expert_cache_sim.py synth --out task-b.jsonl --tokens 256 --task-seed 2 --seed 2
python -B scripts/expert_cache_sim.py run --trace task-b.jsonl --profile-trace task-a.jsonl --budgets-gib 2,4,8,13 --warmup-tokens 32 --bootstrap 200 --seed 0 --out summary.json
```

**What the run demonstrates** (about the tool, not about any model):
- **Every check runs end to end:** the sweep (12,288 rows × 8 policies × 4 budgets) takes about 9 s, and the
  intervals, gaps, marginal curves and hot-set overlap are all produced.
- **The cross-task overlap is visible:** on this synthetic pair it is 0.25. A static set profiled on another task
  lost to plain LRU at every budget (for example 0.203 vs 0.508 hit rate at 2 GiB). This is exactly the effect
  R03 question 3 asks a real trace to settle.
- **LRU's gap to Belady narrows as the budget grows:** from 26.8 % at 2 GiB to 9.7 % at 13 GiB, which crosses
  the 10 % "not a lever" line. On a real trace, that crossing is the decision point.
- **The previous-token predictor adds nothing over LRU** on this trace: it predicts experts LRU still holds. A
  real next-layer predictor needs gate activations, which a routing trace does not contain.

## Smallest useful live test (needs Phase 0 and your approval; not run)

EXP-04 step 1, attended, from the main checkout, under the lease and the supervisor, with no other engine
running:
1. One Strata start of Flash-Next on the 4K repair prompt with `STRATA_ROUTE_DUMP=1` (and `STRATA_ROUTE_STATS=1`,
   which may report the engine's own hit rate), about 15 minutes.
2. Stop if the dump exceeds 2 GiB or the supervisor's write budget.
3. Record the dump's location, schema and size per token. The format is unverified (level E; see the
   [capability audit](../research/architecture-optimisation/inference/installed-capability-audit.md)).
4. Record the run's measured decode ms/token and the GiB read from the supervisor receipt.

**Afterwards, offline:**
- Add a `strata-route-dump` importer for the verified schema.
- Replay the trace with `--engine-policy static+lru` at the run's expert-cache budget.
- Apply the calibration gate.

Only if the gate passes may the simulator decide whether a cache-policy live arm is worth running. With
DFlash2 drafting enabled, the same trace's `verify` rows give the OPP-17 union ratio; if it is 2× or more, file an
upstream Strata issue.

No inference engine is modified by this work. Any engine change needs its own ADR.
