"""PB-11 integration with the existing *synthetic* expert-cache trace format.

A trace represents one hypothetical request, not actual proposal positions.
No live input support, cache calibration, filesystem writes or engine launches.
"""
import hashlib
import json
from scripts import expert_cache_sim as sim
if __package__:
    from .window_cost import windows, summarize
else:
    from window_cost import windows, summarize

MAX_TRACE_BYTES = 8 * 1024 * 1024
MAX_REQUESTS = 32
MAX_TOTAL_BYTES = 32 * 1024 * 1024
MAX_WIDTH = 64

def parse_request(raw):
    if type(raw) is not bytes or not raw or len(raw) > MAX_TRACE_BYTES:
        raise ValueError("bounded synthetic trace bytes required")
    trace = sim.parse_trace(raw.decode("utf-8").splitlines())
    h = trace.header
    if h.get("synthetic") is not True or h.get("source") != "synth":
        raise ValueError("only synthetic generator traces are supported")
    if not trace.rows or any(row[3] != "decode" for row in trace.rows):
        raise ValueError("decode-only positions required; no prefill or verify union expansion")
    # Existing parser allows gaps and partial rows. Window accounting cannot.
    layers, experts, topk = h["layers"], h["experts"], h["topk"]
    if len(trace.rows) % layers:
        raise ValueError("incomplete final position")
    positions = []
    for start in range(0, len(trace.rows), layers):
        chunk = trace.rows[start:start + layers]
        t = start // layers
        by_layer = {}
        for token, layer, routed, _ in chunk:
            if token != t or layer in by_layer or len(routed) != topk:
                raise ValueError("incomplete, duplicate or noncontiguous position")
            by_layer[layer] = routed
        if set(by_layer) != set(range(layers)):
            raise ValueError("missing layer")
        positions.append(tuple(by_layer[layer] for layer in range(layers)))
    sizes = tuple(trace.size(layer) for layer in range(layers))
    return {"sha256": hashlib.sha256(raw).hexdigest(),
            "geometry": (layers, experts, topk, sizes),
            "positions": tuple(positions)}

def compare(raw_requests, widths):
    """Compare union demand on identical synthetic routes, without ranking a policy."""
    if not isinstance(raw_requests, tuple) or not 1 <= len(raw_requests) <= MAX_REQUESTS:
        raise ValueError("bounded tuple of request snapshots required")
    if any(type(raw) is not bytes for raw in raw_requests) or sum(map(len, raw_requests)) > MAX_TOTAL_BYTES:
        raise ValueError("request snapshots exceed byte budget")
    if not isinstance(widths, tuple) or not widths or any(
        type(w) is not int or not 1 <= w <= MAX_WIDTH for w in widths
    ) or tuple(sorted(set(widths))) != widths:
        raise ValueError("widths must be unique increasing integers from 1 to 64")
    parsed = tuple(parse_request(raw) for raw in raw_requests)
    geometry = parsed[0]["geometry"]
    if any(p["geometry"] != geometry for p in parsed):
        raise ValueError("request geometry mismatch")
    layers, experts, topk, sizes = geometry
    requests = tuple(p["positions"] for p in parsed)
    return {
        "evidence": "synthetic_union_method_only",
        "request_sha256": [p["sha256"] for p in parsed],
        "geometry": {"layers": layers, "experts": experts, "topk": topk,
                     "expert_bytes_by_layer": list(sizes)},
        "request_positions": [len(req) for req in requests],
        "widths": [{"width": width, **summarize(windows(requests, sizes, experts, width))}
                   for width in widths],
        "limitations": ["one request per supplied snapshot",
                        "fixed synthetic routes are not counterfactual speculation",
                        "no measured reads, acceptance rates or timing"],
    }

def main():
    # Small deterministic public example: not model geometry or performance.
    raw = tuple(sim.dump_trace(sim.synth_trace(
        layers=4, experts=32, topk=4, tokens=65, expert_bytes=[100, 200, 100, 300],
        task_seed=i, seed=1)).encode("utf-8") for i in (1, 2))
    print(json.dumps(compare(raw, (1, 2, 4, 8)), indent=2))

if __name__ == "__main__":
    main()
