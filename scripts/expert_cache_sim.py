"""Offline MoE expert-cache simulator (OPP-16, EXP-04 step 2; GitHub issue #20).

It replays a routing trace, (token, layer, experts), against cache policies and RAM budgets and reports the hit
rate, bytes read per token and a predicted I/O time per token. It needs no engine, no lease and no model file.
Pure standard library, so it runs in CI (Python 3.12, no numpy or torch).

Reuse: the trace layout and the policy set follow MoE-Infinity's `benchmarks/cache_simulator`
(Apache-2.0; `[layers, seq, topk]` traces, LRU/LFU/Belady/oracle prefetch) and the R03 design in
docs/research/architecture-optimisation/inference/ssd-inference-and-expert-caching.md. The policies here are
re-implemented from their textbook definitions, not copied. That keeps the torch dependency out, and a
MoE-Infinity trace can be imported (import-moe-infinity).

Model (deliberately simple; see docs/model-ecosystem/expert-cache-simulator.md):
- A cache entry is one routed expert of one layer, key (layer, expert), with a byte size from the trace header.
- The accesses form one flat demand sequence in row order (a row = one token at one layer). A miss reads the
  expert's bytes from the drive and inserts it, evicting by the policy. An expert larger than the cache is
  streamed without being cached. Only the incoming key is protected from eviction. A layer's experts are used
  one after another, so an expert the current row has already used may be evicted.
- Under that model, with uniform expert sizes, furthest-next-use (Belady) is the optimal demand policy. The
  tests rely on this. With mixed sizes it is a heuristic bound only, and the report says so.
- Prefetch policies load predicted keys after a row. Their bytes are reported separately (prefetch_bytes),
  because whether they overlap compute is engine-specific.
- predicted_io_ms_per_token = demand bytes per token / drive bytes per s (+ a compute term if one is given).
  This is the I/O component only, until it has been calibrated against a live run (calibrate()).

A synthetic trace (synth) carries "synthetic": true. Its results exercise the method and are not evidence
about any model.
"""
import argparse
import bisect
import hashlib
import heapq
import json
import math
import random
import sys
from collections import OrderedDict, defaultdict
from pathlib import Path

TOOL_VERSION = "0.1.0"
FORMAT = "athena-expert-trace"
FORMAT_VERSION = 1
PHASES = ("prefill", "decode", "verify")
GIB = 2**30

# Flash-Next geometry from config/qwen-shard-1-header.json (48 layers, 512 experts, top-10). The expert volume
# (~43 GB) and drive rate (4.375 GB/s) come from experiments/qwen-profile-estimate-13gib.json. Used only as
# defaults for synthetic traces.
FLASH_NEXT = {"layers": 48, "experts": 512, "topk": 10, "expert_bytes": 43_000_000_000 // (48 * 512),
              "drive_bytes_per_s": 4_375_165_000}

# Calibration gate (EXP-04 acceptance): otherwise the simulator is not used for decisions.
CAL_HIT_PP = 5.0
CAL_MS_REL = 0.20
# R03: if the engine's policy is within this relative hit-rate gap of Belady, cache policy is not the lever.
POLICY_LEVER_GAP = 0.10


# --------------------------------------------------------------------------- trace format

class TraceError(ValueError):
    pass


class Trace:
    """header: dict; rows: list of (t, layer, experts tuple, phase)."""

    def __init__(self, header, rows):
        self.header = header
        self.rows = rows
        eb = header["expert_bytes"]
        self._sizes = list(eb) if isinstance(eb, list) else None
        self._size = None if isinstance(eb, list) else int(eb)

    @property
    def layers(self):
        return self.header["layers"]

    def size(self, layer):
        return self._sizes[layer] if self._sizes is not None else self._size

    @property
    def uniform_sizes(self):
        return self._sizes is None or len(set(self._sizes)) == 1

    def tokens(self):
        return sorted({r[0] for r in self.rows})

    def keys(self):
        for t, layer, experts, phase in self.rows:
            for e in experts:
                yield (layer, e)


def validate_header(h):
    if not isinstance(h, dict) or h.get("format") != FORMAT:
        raise TraceError(f"line 1: not an {FORMAT} header")
    if type(h.get("version")) is not int or h["version"] != FORMAT_VERSION:
        raise TraceError(f"line 1: unsupported version {h.get('version')!r} (expected {FORMAT_VERSION})")
    for k in ("layers", "experts", "topk"):
        if type(h.get(k)) is not int or h[k] <= 0:
            raise TraceError(f"line 1: {k} must be a positive integer")
    if h["topk"] > h["experts"]:
        raise TraceError("line 1: topk must not exceed the number of experts")
    eb = h.get("expert_bytes")
    if isinstance(eb, list):
        if len(eb) != h["layers"] or not all(type(x) is int and x > 0 for x in eb):
            raise TraceError("line 1: expert_bytes list must hold one positive integer per layer")
    elif type(eb) is not int or eb <= 0:
        raise TraceError("line 1: expert_bytes must be a positive integer or a per-layer list")
    if not isinstance(h.get("synthetic"), bool):
        raise TraceError("line 1: synthetic must be true or false")
    return h


def validate_row(row, h, lineno, last_t):
    if not isinstance(row, dict):
        raise TraceError(f"line {lineno}: row is not an object")
    t, layer, experts, phase = row.get("t"), row.get("l"), row.get("e"), row.get("p", "decode")
    if type(t) is not int or t < 0:
        raise TraceError(f"line {lineno}: t must be a non-negative integer")
    if last_t is not None and t < last_t:
        raise TraceError(f"line {lineno}: token index went backwards ({t} after {last_t})")
    if type(layer) is not int or not 0 <= layer < h["layers"]:
        raise TraceError(f"line {lineno}: layer {layer!r} outside 0..{h['layers'] - 1}")
    if phase not in PHASES:
        raise TraceError(f"line {lineno}: phase {phase!r} not in {PHASES}")
    if not isinstance(experts, list) or not experts:
        raise TraceError(f"line {lineno}: e must be a non-empty list")
    if not all(type(e) is int and 0 <= e < h["experts"] for e in experts):
        raise TraceError(f"line {lineno}: expert id outside 0..{h['experts'] - 1}")
    if len(set(experts)) != len(experts):
        raise TraceError(f"line {lineno}: duplicate expert ids in one row")
    # A prefill or verify row may hold the union over a chunk of tokens; a decode row is one token.
    if phase == "decode" and len(experts) > h["topk"]:
        raise TraceError(f"line {lineno}: decode row has {len(experts)} experts, topk is {h['topk']}")
    return (t, layer, tuple(experts), phase)


def parse_trace(lines):
    header, rows, last_t = None, [], None
    for lineno, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            raise TraceError(f"line {lineno}: invalid JSON ({e.msg})") from None
        if header is None:
            header = validate_header(obj)
            continue
        row = validate_row(obj, header, lineno, last_t)
        last_t = row[0]
        rows.append(row)
    if header is None:
        raise TraceError("empty trace: no header")
    if not rows:
        raise TraceError("trace has a header but no rows")
    return Trace(header, rows)


def load_trace_bound(path):
    """Parse and hash the same raw JSONL bytes, without retaining a second full trace."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        def lines():
            for raw in f:
                h.update(raw)
                try:
                    yield raw.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise TraceError("trace is not valid UTF-8") from exc
        trace = parse_trace(lines())
    return trace, h.hexdigest()


def load_trace(path):
    return load_trace_bound(path)[0]


def dump_trace(trace):
    out = [json.dumps(trace.header, sort_keys=True)]
    out += [json.dumps({"t": t, "l": layer, "e": list(e), "p": p}) for t, layer, e, p in trace.rows]
    return "\n".join(out) + "\n"


def write_trace(path, trace):
    Path(path).write_text(dump_trace(trace), encoding="utf-8")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def make_header(layers, experts, topk, expert_bytes, synthetic, model, source, meta=None):
    return validate_header({"format": FORMAT, "version": FORMAT_VERSION, "model": model, "source": source,
                            "layers": layers, "experts": experts, "topk": topk, "expert_bytes": expert_bytes,
                            "synthetic": synthetic, "meta": meta or {}})


def from_moe_infinity(nested, experts, expert_bytes, model="unknown", phase="decode"):
    """Convert MoE-Infinity's `[layers][seq][topk]` routing (as nested lists; `tensor.tolist()` for a .pt
    file, outside CI) into rows ordered token-major, then layer."""
    if not nested or not isinstance(nested, list) or not isinstance(nested[0], list):
        raise TraceError("expected a nested list [layers][seq][topk]")
    layers, seq = len(nested), len(nested[0])
    if any(len(per_layer) != seq for per_layer in nested):
        raise TraceError("every layer must have the same sequence length")
    topk = max(len(nested[layer][t]) for layer in range(layers) for t in range(seq))
    header = make_header(layers, experts, topk, expert_bytes, False, model, "moe-infinity")
    rows, last = [], None
    for t in range(seq):
        for layer in range(layers):
            rows.append(validate_row({"t": t, "l": layer, "e": nested[layer][t], "p": phase},
                                     header, f"[{layer}][{t}]", last))
            last = t
    return Trace(header, rows)


# --------------------------------------------------------------------------- synthetic traces

def _cumulative(weights):
    out, s = [], 0.0
    for w in weights:
        s += w
        out.append(s)
    return out


def synth_trace(layers=FLASH_NEXT["layers"], experts=FLASH_NEXT["experts"], topk=FLASH_NEXT["topk"],
                tokens=256, prefill_tokens=0, expert_bytes=FLASH_NEXT["expert_bytes"], zipf_s=1.0,
                shared_fraction=0.5, repeat_p=0.4, task_seed=0, seed=0, model="synthetic-flash-next-geometry"):
    """A deterministic synthetic routing trace. Per layer, expert popularity is a Zipf mixture: a part shared by
    every task (shared_fraction) and a task-specific part (task_seed). With probability repeat_p a slot reuses
    an expert the previous token used at the same layer (temporal locality). Not evidence about any model."""
    if type(tokens) is not int or tokens <= 0 or type(prefill_tokens) is not int or not 0 <= prefill_tokens <= tokens:
        raise TraceError("tokens must be positive and prefill-tokens must be between zero and tokens")
    if not _finite_in_range(zipf_s, 0, 10) or not _finite_in_range(shared_fraction, 0, 1) or not _finite_in_range(repeat_p, 0, 1):
        raise TraceError("invalid synthetic distribution parameters")
    header = make_header(layers, experts, topk, expert_bytes, True, model, "synth",
                         {"tokens": tokens, "prefill_tokens": prefill_tokens, "zipf_s": zipf_s,
                          "shared_fraction": shared_fraction, "repeat_p": repeat_p, "task_seed": task_seed,
                          "seed": seed, "generator": f"expert_cache_sim {TOOL_VERSION}"})
    rng = random.Random(seed * 1_000_003 + task_seed)
    zipf = [1.0 / (r + 1) ** zipf_s for r in range(experts)]
    cums = []
    for layer in range(layers):
        g = list(range(experts))
        random.Random(7919 + layer).shuffle(g)                    # shared popularity order
        k = list(range(experts))
        random.Random(task_seed * 104_729 + layer).shuffle(k)     # task-specific popularity order
        w = [0.0] * experts
        for rank in range(experts):
            w[g[rank]] += shared_fraction * zipf[rank]
            w[k[rank]] += (1 - shared_fraction) * zipf[rank]
        cums.append(_cumulative(w))
    rows, prev = [], [None] * layers
    for t in range(tokens):
        phase = "prefill" if t < prefill_tokens else "decode"
        for layer in range(layers):
            cum, total, chosen = cums[layer], cums[layer][-1], []
            seen = set()
            while len(chosen) < topk:
                if prev[layer] and rng.random() < repeat_p:
                    e = prev[layer][rng.randrange(len(prev[layer]))]
                else:
                    e = bisect.bisect_left(cum, rng.random() * total)
                    e = min(e, experts - 1)
                if e not in seen:
                    seen.add(e)
                    chosen.append(e)
            prev[layer] = chosen
            rows.append((t, layer, tuple(chosen), phase))
    return Trace(header, rows)


# --------------------------------------------------------------------------- policies

class Policy:
    """Hooks called by simulate(). `nxt` is the flat position of the key's next use (math.inf if none)."""
    name = "policy"
    demand_only = True

    def preload(self, trace, capacity):
        return []

    def over_budget(self, key, size, cache):
        return cache.used + size > cache.capacity

    def hit(self, key, pos, t, nxt):
        pass

    def insert(self, key, pos, t, nxt):
        pass

    def remove(self, key):
        pass

    def victim(self, protected, incoming, cache):
        raise NotImplementedError


class LRU(Policy):
    name = "lru"

    def __init__(self):
        self.order = OrderedDict()

    def hit(self, key, pos, t, nxt):
        self.order.move_to_end(key)

    def insert(self, key, pos, t, nxt):
        self.order[key] = None

    def remove(self, key):
        self.order.pop(key, None)

    def victim(self, protected, incoming, cache):
        for k in self.order:
            if k not in protected:
                return k
        return None


class PerLayerLRU(LRU):
    """Equal byte quota per layer (Palm-Infra-style per-layer partition), LRU inside each layer."""
    name = "per-layer-lru"

    def over_budget(self, key, size, cache):
        return cache.layer_used[key[0]] + size > cache.capacity / cache.layers

    def victim(self, protected, incoming, cache):
        for k in self.order:
            if k[0] == incoming[0] and k not in protected:
                return k
        return None


class _HeapPolicy(Policy):
    """Lazy-deletion min-heap of (score..., version, key); subclasses define score()."""

    def __init__(self):
        self.heap, self.version, self.seq = [], {}, 0

    def _push(self, key, score):
        self.seq += 1
        self.version[key] = self.seq
        heapq.heappush(self.heap, (score, self.seq, key))

    def remove(self, key):
        self.version.pop(key, None)

    def victim(self, protected, incoming, cache):
        stash, found = [], None
        while self.heap:
            entry = heapq.heappop(self.heap)
            score, ver, key = entry
            if self.version.get(key) != ver:
                continue
            if key in protected:
                stash.append(entry)
                continue
            found = key
            stash.append(entry)  # stays valid until remove() is called for it
            break
        for entry in stash:
            heapq.heappush(self.heap, entry)
        return found


class LFU(_HeapPolicy):
    """In-cache LFU: frequency counted while resident, ties broken by least recent use."""
    name = "lfu"

    def __init__(self):
        super().__init__()
        self.count = {}

    def hit(self, key, pos, t, nxt):
        self.count[key] += 1
        self._push(key, (self.count[key], pos))

    def insert(self, key, pos, t, nxt):
        self.count[key] = 1
        self._push(key, (1, pos))

    def remove(self, key):
        super().remove(key)
        self.count.pop(key, None)


class DecayLFU(_HeapPolicy):
    """LFU with exponential decay (half-life in tokens), like Strata's --adapt-decay idea. Implemented by
    growing each new increment as 2**(t / half_life), which keeps the relative order of decayed scores."""

    def __init__(self, half_life_tokens=64):
        super().__init__()
        self.hl = float(half_life_tokens)
        self.name = f"lfu-decay-{half_life_tokens:g}"
        self.score, self.base = {}, 0

    def _inc(self, t):
        if (t - self.base) / self.hl > 500:  # rescale before floats overflow
            f = 2.0 ** (-(t - self.base) / self.hl)
            self.score = {k: v * f for k, v in self.score.items()}
            self.base = t
            self.heap = []
            for k, v in self.score.items():
                self._push(k, (v,))
        return 2.0 ** ((t - self.base) / self.hl)

    def hit(self, key, pos, t, nxt):
        increment = self._inc(t)
        self.score[key] += increment
        self._push(key, (self.score[key],))

    def insert(self, key, pos, t, nxt):
        self.score[key] = self._inc(t)
        self._push(key, (self.score[key],))

    def remove(self, key):
        super().remove(key)
        self.score.pop(key, None)


class Belady(_HeapPolicy):
    """Evict the key whose next use is furthest away (optimal for uniform sizes)."""
    name = "belady"

    def hit(self, key, pos, t, nxt):
        self._push(key, (-nxt,))

    def insert(self, key, pos, t, nxt):
        self._push(key, (-nxt,))


class StaticLRU(LRU):
    """Profile-static pinning (Strata's static profile today): the most frequent keys of a profile fill
    pin_fraction of the budget, are loaded once at start and never evicted; the rest is an LRU tail."""

    def __init__(self, profile_counts, pin_fraction=0.75, label="static"):
        super().__init__()
        self.profile_counts, self.pin_fraction = profile_counts, pin_fraction
        self.name = f"{label}-{int(round(pin_fraction * 100))}+lru"
        self.pinned = set()

    def preload(self, trace, capacity):
        budget, used = capacity * self.pin_fraction, 0
        for key, _ in sorted(self.profile_counts.items(), key=lambda kv: (-kv[1], kv[0])):
            s = trace.size(key[0])
            if used + s > budget:
                break
            self.pinned.add(key)
            used += s
        return sorted(self.pinned)

    def insert(self, key, pos, t, nxt):
        if key not in self.pinned:
            self.order[key] = None

    def hit(self, key, pos, t, nxt):
        if key not in self.pinned:
            self.order.move_to_end(key)


def counts_of(trace):
    c = defaultdict(int)
    for k in trace.keys():
        c[k] += 1
    return dict(c)


# --------------------------------------------------------------------------- simulation

class Cache:
    def __init__(self, capacity, layers):
        self.capacity, self.layers = capacity, layers
        self.resident, self.used, self.layer_used = {}, 0, defaultdict(int)

    def add(self, key, size):
        self.resident[key] = size
        self.used += size
        self.layer_used[key[0]] += size

    def drop(self, key):
        size = self.resident.pop(key)
        self.used -= size
        self.layer_used[key[0]] -= size


def _flat(trace):
    """Flat access list [(row index, key)] and per-key sorted positions (for next-use lookups)."""
    flat, uses = [], defaultdict(list)
    for i, (t, layer, experts, phase) in enumerate(trace.rows):
        for e in experts:
            uses[(layer, e)].append(len(flat))
            flat.append((i, (layer, e)))
    return flat, uses


def _next_use(uses, key, pos):
    lst = uses.get(key)
    if not lst:
        return math.inf
    j = bisect.bisect_right(lst, pos)
    return lst[j] if j < len(lst) else math.inf


def simulate(trace, policy, capacity_bytes, prefetch=None, warmup_tokens=0, _index=None, *, measure_phase=None):
    """Replay the trace. prefetch: None, 'oracle-next' (loads the next row's true experts after each row: an
    upper bound) or 'prev-token' (predicts the next row from the same layer's previous token).
    Count demand metrics after warmup, optionally limited to one phase. All rows still affect cache state."""
    flat, uses = _index or _flat(trace)
    cache = Cache(capacity_bytes, trace.layers)
    stats = {"accesses": 0, "hits": 0, "demand_bytes": 0, "prefetch_bytes": 0, "prefetch_loads": 0,
             "prefetch_used": 0, "bypass": 0, "evictions": 0, "preload_bytes": 0}
    per_token = defaultdict(lambda: [0, 0, 0])      # t -> [accesses, hits, demand bytes]
    per_phase = defaultdict(lambda: [0, 0])          # phase -> [accesses, hits]
    for key in policy.preload(trace, capacity_bytes):
        cache.add(key, trace.size(key[0]))
        stats["preload_bytes"] += trace.size(key[0])
        policy.insert(key, -1, -1, _next_use(uses, key, -1))
    prefetched = set()
    last_by_layer = {}

    def load(key, pos, t, protected):
        size = trace.size(key[0])
        if size > capacity_bytes:
            stats["bypass"] += 1
            return False
        while policy.over_budget(key, size, cache):
            v = policy.victim(protected, key, cache)
            if v is None:
                stats["bypass"] += 1
                return False
            cache.drop(v)
            policy.remove(v)
            prefetched.discard(v)
            stats["evictions"] += 1
        cache.add(key, size)
        policy.insert(key, pos, t, _next_use(uses, key, pos))
        return True

    pos = 0
    rows = trace.rows
    for i, (t, layer, experts, phase) in enumerate(rows):
        measured = t >= warmup_tokens and (measure_phase is None or phase == measure_phase)
        for e in experts:
            key = (layer, e)
            nxt = _next_use(uses, key, pos)
            if key in cache.resident:
                if measured:
                    stats["hits"] += 1
                    per_token[t][1] += 1
                    per_phase[phase][1] += 1
                    if key in prefetched:
                        stats["prefetch_used"] += 1
                prefetched.discard(key)
                policy.hit(key, pos, t, nxt)
            else:
                size = trace.size(layer)
                if measured:
                    stats["demand_bytes"] += size
                    per_token[t][2] += size
                load(key, pos, t, {key})
            if measured:
                stats["accesses"] += 1
                per_token[t][0] += 1
                per_phase[phase][0] += 1
            pos += 1
        last_by_layer[layer] = experts
        if prefetch and i + 1 < len(rows):
            nt, nlayer, nexperts, next_phase = rows[i + 1]
            if prefetch == "oracle-next":
                target = [(nlayer, e) for e in nexperts]
            elif prefetch == "prev-token":
                target = [(nlayer, e) for e in last_by_layer.get(nlayer, ())]
            else:
                raise ValueError(f"unknown prefetch {prefetch!r}")
            protected = set(target)
            for key in target:
                if key not in cache.resident and load(key, pos - 1, t, protected):
                    prefetched.add(key)
                    if nt >= warmup_tokens and (measure_phase is None or next_phase == measure_phase):
                        stats["prefetch_bytes"] += trace.size(key[0])
                        stats["prefetch_loads"] += 1
    n_tokens = len(per_token)
    stats["tokens"] = n_tokens
    stats["hit_rate"] = stats["hits"] / stats["accesses"] if stats["accesses"] else None
    stats["demand_bytes_per_token"] = stats["demand_bytes"] / n_tokens if n_tokens else None
    stats["prefetch_bytes_per_token"] = stats["prefetch_bytes"] / n_tokens if n_tokens else None
    stats["per_phase"] = {p: {"accesses": a, "hit_rate": h / a if a else None} for p, (a, h) in per_phase.items()}
    stats["_per_token"] = dict(per_token)
    return stats


POLICY_NAMES = ("lru", "lfu", "lfu-decay", "per-layer-lru", "static+lru", "lru+prefetch-prev",
                "lru+prefetch-oracle", "belady")


def build(name, trace, profile=None, pin_fraction=0.75, half_life=64):
    """(policy object, prefetch mode) for a policy name. profile: counts used by static+lru."""
    if name == "lru":
        return LRU(), None
    if name == "lfu":
        return LFU(), None
    if name == "lfu-decay":
        return DecayLFU(half_life), None
    if name == "per-layer-lru":
        return PerLayerLRU(), None
    if name == "static+lru":
        label = "static-profile" if profile is not None else "static-self"
        return StaticLRU(profile if profile is not None else counts_of(trace), pin_fraction, label), None
    if name == "lru+prefetch-prev":
        p = LRU()
        p.name, p.demand_only = "lru+prefetch-prev", False
        return p, "prev-token"
    if name == "lru+prefetch-oracle":
        p = LRU()
        p.name, p.demand_only = "lru+prefetch-oracle", False
        return p, "oracle-next"
    if name == "belady":
        return Belady(), None
    raise ValueError(f"unknown policy {name!r}; choose from {POLICY_NAMES}")


# --------------------------------------------------------------------------- analysis

def predicted_ms_per_token(demand_bytes_per_token, drive_bytes_per_s, compute_ms_per_token=0.0):
    if demand_bytes_per_token is None:
        return None
    return compute_ms_per_token + 1000.0 * demand_bytes_per_token / drive_bytes_per_s


def bootstrap_hit_rate(per_token, block_tokens=16, resamples=200, seed=0, level=0.95):
    """Percentile interval for the hit rate from a moving-block bootstrap over tokens. It describes the
    variability of this trace sample under a fixed simulation; it does not cover other prompts or tasks."""
    toks = sorted(per_token)
    if not toks:
        return None
    blocks = [toks[i:i + block_tokens] for i in range(0, len(toks), block_tokens)]
    sums = [(sum(per_token[t][0] for t in b), sum(per_token[t][1] for t in b)) for b in blocks]
    rng = random.Random(seed)
    est = []
    for _ in range(resamples):
        a = h = 0
        for _ in range(len(sums)):
            ba, bh = sums[rng.randrange(len(sums))]
            a += ba
            h += bh
        est.append(h / a if a else 0.0)
    est.sort()
    lo = est[int((1 - level) / 2 * (resamples - 1))]
    hi = est[int((1 + level) / 2 * (resamples - 1))]
    return {"low": lo, "high": hi, "level": level, "block_tokens": block_tokens, "resamples": resamples,
            "blocks": len(blocks)}


def _measured_strata_trace(trace):
    return trace is not None and trace.header["synthetic"] is False and trace.header.get("source") == "strata-route-dump"


def _complete_decode(trace):
    groups = defaultdict(list)
    non_decode = set()
    for token, layer, experts, phase in trace.rows:
        if phase == "decode":
            groups[token].append((layer, len(experts)))
        else:
            non_decode.add(token)
    tokens = sorted(groups)
    expected = [(layer, trace.header["topk"]) for layer in range(trace.layers)]
    return (bool(tokens) and not non_decode.intersection(groups)
            and not any(token > tokens[0] for token in non_decode)
            and all(b == a + 1 for a, b in zip(tokens, tokens[1:]))
            and all(sorted(rows) == expected for rows in groups.values()))


def _same_geometry(a, b):
    return (all(a.header[k] == b.header[k] for k in ("layers", "experts", "topk"))
            and all(a.size(i) == b.size(i) for i in range(a.layers)))


def _finite_in_range(value, minimum, maximum=math.inf):
    return type(value) in (int, float) and math.isfinite(value) and minimum <= value <= maximum


LIVE_RECEIPT_KIND = "strata-decode-measurement"
LIVE_RECEIPT_KEYS = ("kind", "trace_sha256", "engine_policy", "budget_gib", "decode_hit_rate", "decode_ms_per_token")


def load_live_receipt(receipt_path, trace_sha):
    """Read an EXP-04 measurement and bind it to the digest of the bytes actually parsed.

    Returns {"metrics": {...}, "binding": {...} or None, "problems": [...]}. The binding is only set when the
    receipt names this exact trace file, so live metrics can never be paired with a different (or relabelled)
    trace. Malformed files raise TraceError."""
    try:
        raw = Path(receipt_path).read_bytes()
        data = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise TraceError(f"live receipt unreadable: {e}") from None
    if not isinstance(data, dict) or any(k not in data for k in LIVE_RECEIPT_KEYS):
        raise TraceError(f"live receipt must be a JSON object with {', '.join(LIVE_RECEIPT_KEYS)}")
    problems = []
    if data["kind"] != LIVE_RECEIPT_KIND:
        problems.append(f"live receipt kind must be {LIVE_RECEIPT_KIND!r}")
    if not isinstance(data["trace_sha256"], str) or data["trace_sha256"].lower() != trace_sha:
        problems.append("live receipt does not name this trace's SHA-256")
    binding = None if problems else {"receipt_sha256": hashlib.sha256(raw).hexdigest(), "trace_sha256": trace_sha}
    metrics = {k: data[k] for k in ("engine_policy", "budget_gib", "decode_hit_rate", "decode_ms_per_token")}
    return {"metrics": metrics, "binding": binding, "problems": problems}


def calibrate(sim_hit_rate, live_hit_rate, sim_ms_per_token=None, live_ms_per_token=None,
              hit_pp=CAL_HIT_PP, ms_rel=CAL_MS_REL, *, trace=None, binding=None):
    """Compare matched, undrafted decode observations from EXP-04.

    binding: the verified receipt binding from load_live_receipt; without one the verdict is never usable."""
    problems = []
    out = {"scope": "decode", "hit_delta_pp": None, "ms_rel_error": None, "hit_tolerance_pp": hit_pp,
           "ms_tolerance_rel": ms_rel, "live_receipt": binding, "problems": problems}
    if not (isinstance(binding, dict) and all(isinstance(binding.get(k), str) and len(binding[k]) == 64
                                              for k in ("receipt_sha256", "trace_sha256"))):
        problems.append("calibration requires a live run receipt bound to the trace SHA-256 (--live-receipt)")
    if not _measured_strata_trace(trace):
        problems.append("calibration requires a measured Strata routing trace")
    else:
        phases = {phase for _, _, _, phase in trace.rows}
        if "verify" in phases or "decode" not in phases:
            problems.append("calibration requires an undrafted decode run")
        if not _complete_decode(trace):
            problems.append("calibration requires contiguous decode tokens with one full top-k row per layer")

    if not (_finite_in_range(sim_hit_rate, 0, 1) and _finite_in_range(live_hit_rate, 0, 1)):
        problems.append("simulated and live decode hit rates must be finite numbers in [0, 1]")
    else:
        delta_pp = 100.0 * (sim_hit_rate - live_hit_rate)
        out["hit_delta_pp"] = delta_pp
        if abs(delta_pp) > hit_pp and not math.isclose(abs(delta_pp), hit_pp):
            problems.append(f"hit rate off by {delta_pp:+.2f} pp (limit {hit_pp} pp)")

    if not (_finite_in_range(sim_ms_per_token, 0) and _finite_in_range(live_ms_per_token, 0)
            and live_ms_per_token > 0):
        problems.append("decode ms/token must be finite, with a non-negative simulation and positive measurement")
    else:
        rel_error = (sim_ms_per_token - live_ms_per_token) / live_ms_per_token
        if math.isfinite(rel_error):
            out["ms_rel_error"] = rel_error
        if abs(rel_error) > ms_rel and not math.isclose(abs(rel_error), ms_rel):
            problems.append(f"ms/token off by {rel_error:+.1%} (limit {ms_rel:.0%})")
    out["ok"] = out["use_for_decisions"] = not problems
    return out


def gap_to_belady(policy_hit, belady_hit):
    """Relative hit-rate gap (belady - policy) / belady, and the R03 rule: within 10 % -> not the lever."""
    if not belady_hit:
        return None
    gap = (belady_hit - policy_hit) / belady_hit
    return {"relative_gap": gap, "policy_is_lever": gap > POLICY_LEVER_GAP + 1e-9,  # exact 10 % is "within"
            "threshold": POLICY_LEVER_GAP}


def marginal_per_gib(points):
    """points: [(budget_gib, hit_rate)] sorted by budget -> hit-rate gain (pp) per extra GiB between neighbours."""
    out = []
    for (b0, h0), (b1, h1) in zip(points, points[1:]):
        out.append({"from_gib": b0, "to_gib": b1, "pp_per_gib": 100.0 * (h1 - h0) / (b1 - b0)})
    return out


def hot_set_jaccard(trace_a, trace_b, top_n):
    """Overlap of the top_n most frequent (layer, expert) keys of two traces (cross-task hot-set stability)."""
    def top(trace):
        return {k for k, _ in sorted(counts_of(trace).items(), key=lambda kv: (-kv[1], kv[0]))[:top_n]}
    a, b = top(trace_a), top(trace_b)
    return len(a & b) / len(a | b) if a | b else None


def union_stats(trace):
    """Mean distinct experts per row by phase (OPP-17: verify-time union vs decode)."""
    acc = defaultdict(lambda: [0, 0])
    for t, layer, experts, phase in trace.rows:
        acc[phase][0] += len(experts)
        acc[phase][1] += 1
    out = {p: s / n for p, (s, n) in acc.items()}
    if "verify" in out and "decode" in out and out["decode"]:
        out["verify_over_decode"] = out["verify"] / out["decode"]
    return out


def run_sweep(trace, policies, budgets_gib, drive_bytes_per_s, compute_ms_per_token=0.0, warmup_tokens=0,
              profile=None, pin_fraction=0.75, half_life=64, bootstrap=200, seed=0):
    index = _flat(trace)
    results = []
    for gib in budgets_gib:
        cap = int(gib * GIB)
        row = {"budget_gib": gib, "policies": {}}
        for name in policies:
            pol, pf = build(name, trace, profile, pin_fraction, half_life)
            s = simulate(trace, pol, cap, prefetch=pf, warmup_tokens=warmup_tokens, _index=index)
            per_token = s.pop("_per_token")
            s["policy"] = pol.name
            # Belady is the bound only for cold-start demand paging: a preloaded (warm) policy or a prefetching
            # one reads bytes outside the demand stream, so its gap to Belady is not a like-for-like comparison.
            s["comparable_to_belady"] = pol.demand_only and not s["preload_bytes"]
            s["predicted_io_ms_per_token"] = predicted_ms_per_token(s["demand_bytes_per_token"], drive_bytes_per_s,
                                                                    compute_ms_per_token)
            s["hit_rate_ci"] = bootstrap_hit_rate(per_token, resamples=bootstrap, seed=seed) if bootstrap else None
            row["policies"][name] = s
        if "belady" in row["policies"]:
            bh = row["policies"]["belady"]["hit_rate"]
            row["gap_to_belady"] = {n: gap_to_belady(p["hit_rate"], bh) for n, p in row["policies"].items()
                                    if n != "belady" and p["hit_rate"] is not None and p["comparable_to_belady"]}
        results.append(row)
    marginal = {}
    for name in policies:
        pts = [(r["budget_gib"], r["policies"][name]["hit_rate"]) for r in results]
        marginal[name] = marginal_per_gib(pts)
    return {"budgets": results, "marginal_hit_rate": marginal}


# --------------------------------------------------------------------------- CLI

def _cmd_synth(a):
    tr = synth_trace(layers=a.layers, experts=a.experts, topk=a.topk, tokens=a.tokens,
                     prefill_tokens=a.prefill_tokens, expert_bytes=a.expert_bytes, zipf_s=a.zipf_s,
                     shared_fraction=a.shared_fraction, repeat_p=a.repeat_p, task_seed=a.task_seed, seed=a.seed)
    write_trace(a.out, tr)
    print(f"wrote synthetic trace {a.out}: {len(tr.rows)} rows, sha256 {sha256_file(a.out)}")
    return 0


def _cmd_import(a):
    nested = json.loads(Path(a.input).read_text(encoding="utf-8"))
    tr = from_moe_infinity(nested, a.experts, a.expert_bytes, model=a.model)
    write_trace(a.out, tr)
    print(f"wrote {a.out}: {len(tr.rows)} rows")
    return 0


def _cmd_run(a):
    trace, trace_sha = load_trace_bound(a.trace)
    profile_trace, profile_sha = load_trace_bound(a.profile_trace) if a.profile_trace else (None, None)
    profile = counts_of(profile_trace) if profile_trace else None
    try:
        budgets = [float(x) for x in a.budgets_gib.split(",")]
    except ValueError as exc:
        raise TraceError("budgets-gib must contain numbers") from exc
    if not all(_finite_in_range(b, 0) and b > 0 for b in budgets) or budgets != sorted(set(budgets)):
        raise TraceError("budgets-gib must be finite, positive, unique and increasing")
    if not _finite_in_range(a.pin_fraction, 0, 1) or not _finite_in_range(a.half_life, 0) or a.half_life == 0:
        raise TraceError("pin-fraction must be in [0,1] and half-life must be positive")
    if a.bootstrap < 0 or a.warmup_tokens < 0 or a.warmup_tokens > max(trace.tokens()):
        raise TraceError("bootstrap and warmup-tokens must be non-negative and warmup must leave measured rows")
    if profile_trace is not None and not _same_geometry(trace, profile_trace):
        raise TraceError("profile trace geometry differs from the evaluated trace")
    if not _finite_in_range(a.drive_gbps * 1e9, 0) or a.drive_gbps == 0:
        raise TraceError("drive-gbps must be finite and positive")
    if not _finite_in_range(a.compute_ms_per_token, 0):
        raise TraceError("compute-ms-per-token must be finite and non-negative")
    policies = a.policies.split(",")
    if len(policies) != len(set(policies)) or any(p not in POLICY_NAMES for p in policies):
        raise TraceError("policies must be unique supported names")
    sweep = run_sweep(trace, policies, budgets, a.drive_gbps * 1e9, a.compute_ms_per_token, a.warmup_tokens,
                      profile, a.pin_fraction, a.half_life, a.bootstrap, a.seed)
    warnings = []
    if trace.header["synthetic"]:
        warnings.append("SYNTHETIC trace: results exercise the method only; they are not evidence about any model")
    if not trace.uniform_sizes:
        warnings.append("mixed expert sizes: Belady is a furthest-next-use heuristic here, not a proven optimum")
    if "static+lru" in policies and profile is None:
        warnings.append("static+lru profiled on the evaluated trace itself (optimistic); pass --profile-trace")
    warnings.append("predicted_io_ms_per_token is the demand-I/O term only and is uncalibrated (EXP-04 gate)")
    receipt = {"tool": "scripts/expert_cache_sim.py", "tool_version": TOOL_VERSION,
               "trace": {"path": Path(a.trace).name, "sha256": trace_sha, "header": trace.header,
                         "rows": len(trace.rows), "tokens": len(trace.tokens()), "union": union_stats(trace)},
               "profile_trace": ({"path": Path(a.profile_trace).name, "sha256": profile_sha}
                                 if a.profile_trace else None),
               "args": _portable_args(a),
               "warnings": warnings, "results": sweep}
    if profile_trace is not None:
        # Hot-set stability (R03 question 3): overlap of the keys that fit the smallest budget, by frequency.
        top_n = int(min(float(x) for x in a.budgets_gib.split(",")) * GIB // max(trace.size(0), 1))
        receipt["profile_hot_set_jaccard"] = {"top_n": top_n, "jaccard": hot_set_jaccard(profile_trace, trace, top_n)}
    if a.live_receipt:
        receipt["calibration"] = _calibrate_run(a, trace, profile_trace, profile, budgets, policies, trace_sha)
    out = json.dumps(receipt, indent=2, sort_keys=True, default=str, allow_nan=False)
    if a.out:
        Path(a.out).write_text(out + "\n", encoding="utf-8")
    _print_table(sweep, warnings)
    if "calibration" in receipt:
        verdict = receipt["calibration"]
        print("\nDecode calibration passed." if verdict["ok"] else "\nDecode calibration evidence did not pass.")
        for problem in verdict["problems"]:
            print(f"  {problem}")
    return 0


def _calibrate_run(a, trace, profile_trace, profile, budgets, policies, trace_sha):
    live = load_live_receipt(a.live_receipt, trace_sha)
    engine_policy, budget_gib = live["metrics"]["engine_policy"], live["metrics"]["budget_gib"]
    if (not isinstance(budget_gib, (int, float)) or isinstance(budget_gib, bool) or budget_gib not in budgets
            or engine_policy not in policies):
        raise TraceError("calibration needs the live receipt's budget_gib among the budgets and its engine_policy "
                         "among the policies")
    policy, prefetch = build(engine_policy, trace, profile, a.pin_fraction, a.half_life)
    stats = simulate(trace, policy, int(budget_gib * GIB), prefetch, a.warmup_tokens, measure_phase="decode")
    ms_per_token = predicted_ms_per_token(stats["demand_bytes_per_token"], a.drive_gbps * 1e9,
                                          a.compute_ms_per_token)
    verdict = calibrate(stats["hit_rate"], live["metrics"]["decode_hit_rate"], ms_per_token,
                        live["metrics"]["decode_ms_per_token"], trace=trace, binding=live["binding"])
    verdict["problems"][:0] = live["problems"]
    verdict["ok"] = verdict["use_for_decisions"] = not verdict["problems"]
    verdict["live_metrics"] = {k: (v if not isinstance(v, float) or math.isfinite(v) else str(v))
                               for k, v in live["metrics"].items()}
    if engine_policy in ("belady", "lru+prefetch-oracle", "lru+prefetch-prev"):
        verdict["problems"].append("calibration requires a non-oracle demand policy; prefetch timing is not modelled")
        verdict["ok"] = verdict["use_for_decisions"] = False
    if engine_policy == "static+lru" and (
        not _measured_strata_trace(profile_trace) or profile_trace.rows == trace.rows
        or not _same_geometry(trace, profile_trace) or profile_trace.header.get("model") != trace.header.get("model")
        or not _complete_decode(profile_trace)
    ):
        verdict["problems"].append("static+lru calibration requires a separate measured routing profile")
        verdict["ok"] = verdict["use_for_decisions"] = False
    verdict.update(sim_decode_hit_rate=stats["hit_rate"], sim_decode_ms_per_token=ms_per_token,
                   sim_decode_tokens=stats["tokens"])
    return verdict


def _portable_args(a):
    """CLI arguments for the receipt, with file paths reduced to their names (no local paths in receipts)."""
    out = {}
    for k, v in vars(a).items():
        if k == "func":
            continue
        if isinstance(v, float) and not math.isfinite(v):
            v = str(v)
        out[k] = Path(v).name if k in ("trace", "profile_trace", "out", "live_receipt") and v else v
    return out


def _print_table(sweep, warnings):
    for w in warnings:
        print("WARNING:", w)
    for r in sweep["budgets"]:
        print(f"\nbudget {r['budget_gib']:g} GiB")
        for name, p in r["policies"].items():
            ci = p.get("hit_rate_ci")
            cis = f" [{ci['low']:.3f}, {ci['high']:.3f}]" if ci else ""
            gap = (r.get("gap_to_belady") or {}).get(name)
            gs = f"  gap {gap['relative_gap']:+.1%}" if gap else ""
            extra = ""
            if p["prefetch_bytes"]:
                extra += f"  +prefetch {p['prefetch_bytes_per_token'] / 2**20:.1f} MiB/tok"
            if p["preload_bytes"]:
                extra += f"  (warm: {p['preload_bytes'] / GIB:.2f} GiB preloaded)"
            print(f"  {name:22s} hit {p['hit_rate']:.3f}{cis}  read {p['demand_bytes_per_token'] / 2**20:8.1f} MiB/tok"
                  f"  io {p['predicted_io_ms_per_token']:8.1f} ms/tok{gs}{extra}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("synth", help="write a deterministic synthetic trace (labelled synthetic)")
    s.add_argument("--out", required=True)
    s.add_argument("--layers", type=int, default=FLASH_NEXT["layers"])
    s.add_argument("--experts", type=int, default=FLASH_NEXT["experts"])
    s.add_argument("--topk", type=int, default=FLASH_NEXT["topk"])
    s.add_argument("--expert-bytes", type=int, default=FLASH_NEXT["expert_bytes"])
    s.add_argument("--tokens", type=int, default=256)
    s.add_argument("--prefill-tokens", type=int, default=0)
    s.add_argument("--zipf-s", type=float, default=1.0)
    s.add_argument("--shared-fraction", type=float, default=0.5)
    s.add_argument("--repeat-p", type=float, default=0.4)
    s.add_argument("--task-seed", type=int, default=0)
    s.add_argument("--seed", type=int, default=0)
    s.set_defaults(func=_cmd_synth)
    m = sub.add_parser("import-moe-infinity", help="convert a [layers][seq][topk] JSON routing array")
    m.add_argument("--input", required=True)
    m.add_argument("--out", required=True)
    m.add_argument("--experts", type=int, required=True)
    m.add_argument("--expert-bytes", type=int, required=True)
    m.add_argument("--model", default="unknown")
    m.set_defaults(func=_cmd_import)
    r = sub.add_parser("run", help="sweep policies x budgets and write a JSON receipt")
    r.add_argument("--trace", required=True)
    r.add_argument("--out")
    r.add_argument("--policies", default=",".join(POLICY_NAMES))
    r.add_argument("--budgets-gib", default="1,2,4,8,13")
    r.add_argument("--drive-gbps", type=float, default=FLASH_NEXT["drive_bytes_per_s"] / 1e9,
                   help="drive read rate in GB/s (default: the profiled models drive)")
    r.add_argument("--compute-ms-per-token", type=float, default=0.0)
    r.add_argument("--warmup-tokens", type=int, default=0)
    r.add_argument("--profile-trace", help="trace whose frequencies drive static+lru (e.g. another task)")
    r.add_argument("--pin-fraction", type=float, default=0.75)
    r.add_argument("--half-life", type=float, default=64)
    r.add_argument("--bootstrap", type=int, default=200)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--live-receipt", help="EXP-04 live decode measurement JSON naming this trace's SHA-256; "
                   "supplies the engine policy, budget and live metrics for the calibration gate")
    r.set_defaults(func=_cmd_run)
    a = ap.parse_args(argv)
    try:
        return a.func(a)
    except TraceError as e:
        print(f"trace error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
