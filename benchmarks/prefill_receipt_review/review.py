"""Offline descriptive review of the existing Measure-Qwen36Prefill.py receipt."""
import hashlib
import json
import math
import re

_SHA = re.compile(r"[0-9a-f]{64}")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_MAX_BYTES = 4 * 1024 * 1024


def _pin(v, pattern=_SHA):
    return isinstance(v, str) and pattern.fullmatch(v) is not None


def _int(v):
    return type(v) is int and v > 0


def _num(v, zero=False):
    return type(v) in (int, float) and 0 <= v <= 10**12 and (zero or v > 0)


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON field")
        result[k] = v
    return result


def _constant(value):
    raise ValueError("invalid JSON constant: " + value)


def review(raw, *, receipt_sha256, frozen):
    """Read and hash the exact same bytes. Pins must be supplied externally.

    This is a receipt consistency check, not proof of provenance, measured
    clock accuracy, model quality, resource safety or experiment acceptance.
    """
    errors = []
    result = {"status": "blocked_no_comparison", "errors": errors,
              "comparison": None, "promotion_authorized": False}

    def need(condition, message):
        if not condition:
            errors.append(message)

    if (type(raw) is not bytes or not 0 < len(raw) <= _MAX_BYTES
            or not _pin(receipt_sha256)
            or hashlib.sha256(raw).hexdigest() != receipt_sha256):
        errors.append("receipt_bytes_or_pin_invalid")
        return result
    try:
        rec = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                         parse_constant=_constant)
    except (ValueError, RecursionError):
        errors.append("invalid_receipt_json")
        return result
    if not isinstance(rec, dict) or not isinstance(frozen, dict):
        errors.append("malformed_receipt_or_plan")
        return result
    required = {"model", "engine", "context", "model_sha256", "git_commit",
                "runtime_files", "prompt_sha256", "large_mib", "small_mib"}
    if frozen.keys() != required:
        errors.append("malformed_plan")
        return result
    for k in ("model", "engine"):
        need(isinstance(frozen[k], str) and bool(frozen[k]) and rec.get(k) == frozen[k], "pin:" + k)
    need(frozen["engine"] == "inferssd", "unsupported_engine")
    need(_int(frozen["context"]) and type(rec.get("context")) is int
         and rec["context"] == frozen["context"], "context_pin")
    need(rec.get("status") == "completed" and type(rec.get("exit_code")) is int
         and rec["exit_code"] == 0, "run_not_completed")
    cleanup = rec.get("cleanup")
    need(rec.get("cleanup_ok") is True and rec.get("lease_released") is True
         and isinstance(cleanup, dict) and cleanup.get("ok") is True
         and not rec.get("recovery_barrier") and not rec.get("abort")
         and not rec.get("error") and not rec.get("telemetry_error"), "run_cleanup_or_evidence")
    ident = rec.get("model_identity")
    need(_pin(frozen["model_sha256"]) and isinstance(ident, dict)
         and ident.get("ok") is True and ident.get("pinned_sha256") == frozen["model_sha256"],
         "model_identity")
    rt = rec.get("runtime")
    files = frozen["runtime_files"]
    need(isinstance(files, dict) and bool(files) and all(
        isinstance(k, str) and bool(k) and _pin(v) for k, v in files.items())
         and _pin(frozen["git_commit"], _COMMIT) and isinstance(rt, dict)
         and rt.get("git_commit") == frozen["git_commit"] and rt.get("git_dirty") is False
         and rt.get("files") == files, "runtime_identity")
    prompts = frozen["prompt_sha256"]
    if not (isinstance(prompts, list) and len(prompts) == 2
            and all(_pin(p) for p in prompts) and prompts[0] != prompts[1]):
        errors.append("invalid_prompt_pins")
        return result
    method = rec.get("method")
    need(isinstance(method, dict) and method.get("prompts_sha256") == prompts
         and type(method.get("output_tokens")) is int and method["output_tokens"] == 16
         and method.get("thinking") is False and method.get("cache_prompt") is False,
         "method_mismatch")
    a, b = frozen["large_mib"], frozen["small_mib"]
    if not (_int(a) and _int(b) and a > b):
        errors.append("invalid_budget_pins")
        return result
    expected = [{"code": code, "label": label, "host_budget_mib": budget}
                for code, label, budget in (("A", "large", a), ("B", "small", b),
                                            ("A", "large", a))]
    need(rec.get("order") == "ABA" and rec.get("plan") == expected, "plan_mismatch")
    arms = rec.get("arms")
    if not isinstance(arms, list) or len(arms) != 3:
        errors.append("missing_or_extra_arms")
        return result
    rows = []
    for i, (arm, plan) in enumerate(zip(arms, expected)):
        label = "arm:" + str(i) + ":"
        if not isinstance(arm, dict):
            errors.append(label + "invalid")
            continue
        need(type(arm.get("index")) is int and arm["index"] == i
             and all(arm.get(k) == v for k, v in plan.items()), label + "identity")
        admission = arm.get("admission")
        need(isinstance(admission, dict)
             and admission.get("selected_mib") == plan["host_budget_mib"]
             and admission.get("requested_mib") == plan["host_budget_mib"],
             label + "admission")
        ec = arm.get("engine_cleanup")
        need(arm.get("status") == "done" and isinstance(ec, dict) and ec.get("ok") is True
             and not arm.get("error"), label + "failed_or_unclean")
        reqs = arm.get("requests")
        if not isinstance(reqs, list) or len(reqs) != 2:
            errors.append(label + "request_count")
            continue
        for j, req in enumerate(reqs):
            name = label + "request:" + str(j) + ":"
            if not isinstance(req, dict):
                errors.append(name + "invalid")
                continue
            need(type(req.get("index")) is int and req["index"] == j
                 and req.get("prompt_sha256") == prompts[j] and not req.get("error"),
                 name + "identity_or_error")
            need(_int(req.get("prompt_n")), name + "prompt_tokens")
            need(_num(req.get("prompt_ms")) and _num(req.get("wall_s"))
                 and _num(req.get("system_read_gib"), zero=True), name + "metrics")
            rows.append(req)
    if errors or len(rows) != 6:
        return result
    for j in range(2):
        same = [rows[i * 2 + j]["prompt_n"] for i in range(3)]
        need(len(set(same)) == 1, "prompt_token_count_mismatch:" + str(j))
    if errors:
        return result

    comparisons = []
    for j in range(2):
        r1, rb, r2 = (rows[i * 2 + j] for i in range(3))
        item = {"prompt_index": j, "prompt_tokens": rb["prompt_n"]}
        for field in ("prompt_ms", "wall_s", "system_read_gib"):
            first, small, last = (r[field] for r in (r1, rb, r2))
            mean = (first + last) / 2
            item[field] = {"a1": first, "b": small, "a2": last,
                           "a_mean": mean, "b_minus_a_mean": small - mean,
                           "a_repeat_delta": last - first,
                           "b_relative_to_a_pct": 100 * (small - mean) / mean if mean else None}
        comparisons.append(item)
    result.update(status="consistent_receipt_descriptive_only", comparison=comparisons)
    return result
