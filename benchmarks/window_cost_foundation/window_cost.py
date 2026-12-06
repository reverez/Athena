"""Offline PB-11 union accounting; no cache, engine, I/O or routing prediction."""
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class Window:
    request: int
    start: int
    length: int
    token_expert_bytes: int
    union_expert_bytes: int

@dataclass(frozen=True)
class Assumption:
    # Expected committed tokens, including optional verifier bonus.
    emitted_tokens: float
    fixed_ms: float
    per_position_ms: float
    resident_fraction: float
    read_bytes_per_second: float

def _integer(x):
    return type(x) is int

def _number(x):
    return type(x) in (int, float) and isfinite(x)

def windows(requests, expert_bytes, expert_count, width):
    """Requests: tuple of requests, each tuple of positions, each tuple of layers,
    each layer a tuple of distinct routed expert IDs. No crossing request edges.
    Output counts only routed expert demand, not measured or physical reads.
    """
    if not _integer(width) or width < 1:
        raise ValueError("invalid width")
    if not _integer(expert_count) or expert_count < 1:
        raise ValueError("invalid expert count")
    if not isinstance(expert_bytes, tuple) or not expert_bytes or any(
        not _integer(b) or b <= 0 for b in expert_bytes
    ):
        raise ValueError("invalid layer byte sizes")
    if not isinstance(requests, tuple) or not requests:
        raise ValueError("requests must be a nonempty tuple")
    result = []
    for request_id, request in enumerate(requests):
        if not isinstance(request, tuple) or not request:
            raise ValueError("empty or malformed request")
        for position in request:
            if not isinstance(position, tuple) or len(position) != len(expert_bytes):
                raise ValueError("layer geometry mismatch")
            for layer in position:
                if not isinstance(layer, tuple) or not layer or any(
                    not _integer(e) or not 0 <= e < expert_count for e in layer
                ) or len(set(layer)) != len(layer):
                    raise ValueError("invalid expert IDs")
        for start in range(0, len(request), width):
            chunk = request[start:start + width]
            union = [set() for _ in expert_bytes]
            naive = 0
            for position in chunk:
                for i, layer in enumerate(position):
                    union[i].update(layer)
                    naive += len(layer) * expert_bytes[i]
            distinct = sum(len(u) * b for u, b in zip(union, expert_bytes))
            result.append(Window(request_id, start, len(chunk), naive, distinct))
    return tuple(result)

def summarize(records):
    if not records:
        raise ValueError("no windows")
    positions = sum(w.length for w in records)
    naive = sum(w.token_expert_bytes for w in records)
    union = sum(w.union_expert_bytes for w in records)
    return {
        "windows": len(records),
        "positions": positions,
        "unshared_expert_bytes": naive,
        "within_window_union_bytes": union,
        "union_bytes_per_position": union / positions,
        "within_window_reuse_fraction": 1 - union / naive,
    }

def scenario(records, assumptions):
    """A serial additive what-if cost, not a latency prediction.

    Each actual window length needs explicit assumptions, including tails.
    Uniform resident fraction is hypothetical and is NOT cache replay.
    Fixed/per-position costs must exclude the separately added read term.
    """
    if not records:
        raise ValueError("no windows")
    lengths = {w.length for w in records}
    if set(assumptions) != lengths:
        raise ValueError("exact assumptions required for each actual window length")
    for length in lengths:
        a = assumptions[length]
        if not isinstance(a, Assumption) or not all(_number(x) for x in (
            a.emitted_tokens, a.fixed_ms, a.per_position_ms, a.resident_fraction,
            a.read_bytes_per_second
        )):
            raise ValueError("invalid scenario values")
        if not (0 < a.emitted_tokens <= length + 1 and a.fixed_ms >= 0
                and a.per_position_ms >= 0 and 0 <= a.resident_fraction <= 1
                and a.read_bytes_per_second > 0):
            raise ValueError("scenario values out of range")
    total_tokens = total_ms = read_bytes = 0.0
    for w in records:
        a = assumptions[w.length]
        read = w.union_expert_bytes * (1 - a.resident_fraction)
        read_bytes += read
        total_tokens += a.emitted_tokens
        total_ms += a.fixed_ms + w.length * a.per_position_ms + 1000 * read / a.read_bytes_per_second
    if not all(isfinite(x) for x in (total_ms, total_tokens, read_bytes)) or total_ms <= 0:
        raise ValueError("invalid total scenario cost")
    return {
        "evidence": "hypothetical_not_calibrated",
        "expected_emitted_tokens": total_tokens,
        "serial_assumed_ms": total_ms,
        "assumed_read_bytes": read_bytes,
        "scenario_tokens_per_second": 1000 * total_tokens / total_ms,
        "assumed_read_bytes_per_emitted_token": read_bytes / total_tokens,
    }
