"""Offline review of native daemon settlement receipts. Never controls a lease."""
import hashlib
import json
import re
from datetime import datetime

SHA = re.compile(r"[0-9a-f]{64}")
TASK = re.compile(r"t-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}")


class Invalid(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Invalid(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def invalid_constant(value):
    raise Invalid("nonfinite JSON constant")


def load(raw, pin):
    require(type(raw) is bytes and 0 < len(raw) <= 4 * 1024 * 1024
            and isinstance(pin, str) and SHA.fullmatch(pin) and sha(raw) == pin,
            "receipt byte pin mismatch")
    try:
        result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                            parse_constant=invalid_constant)
    except (ValueError, RecursionError) as exc:
        raise Invalid("invalid receipt JSON") from exc
    require(isinstance(result, dict), "receipt object required")
    return result


def instant(value):
    require(isinstance(value, str), "missing timestamp")
    try:
        result = datetime.fromisoformat(value)
    except ValueError as exc:
        raise Invalid("invalid timestamp") from exc
    require(result.tzinfo is not None and result.utcoffset() is not None,
            "timezone required")
    return result


def review(task_raw, session_raw, observer_raw, *, task_pin, session_pin,
           observer_pin, expected_task_id, expected_receipt_path):
    """Compare externally pinned exact bytes and conservative single-session declarations.

    Observer must be independent, contemporaneous, and cover all sessions in
    the attended task slot. This function cannot prove that assertion or
    authenticate the observer. Native runner reports only its last owned session;
    do not infer complete session coverage from the task receipt alone.
    """
    task = load(task_raw, task_pin)
    session = load(session_raw, session_pin)
    observer = load(observer_raw, observer_pin)
    require(isinstance(expected_task_id, str) and TASK.fullmatch(expected_task_id)
            and task.get("id") == expected_task_id, "task identity")
    require(type(task.get("schema")) is int and task["schema"] == 1
            and task.get("status") == "done" and "runner" in task and task["runner"] is None
            and task.get("error") is None and not task.get("warnings"), "task not settled")
    final = task.get("result")
    require(isinstance(final, dict) and final.get("verified") is True
            and not final.get("warnings"), "task verification incomplete")
    require(isinstance(expected_receipt_path, str) and bool(expected_receipt_path.strip())
            and "\x00" not in expected_receipt_path, "missing external receipt reference")
    cleanup = task.get("session_cleanup")
    require(isinstance(cleanup, dict) and cleanup.get("status") == "stopped"
            and cleanup.get("ok") is True and cleanup.get("receipt") == expected_receipt_path
            and "abort" in cleanup and cleanup["abort"] is None, "task cleanup incomplete")
    require(session.get("receipt_written") is True and session.get("cleanup_ok") is True
            and session.get("lease_released") is True and session.get("recovery_required") is False
            and session.get("cleanup_problems") == [] and session.get("warnings") == []
            and session.get("telemetry_errors") == [] and "abort" in session
            and session["abort"] is None, "daemon settlement incomplete")
    for key in ("receipt_error", "session_state_error", "lease_release_error",
                "recovery_barrier", "recovery_barrier_error"):
        require(not session.get(key), "daemon error:" + key)
    detail = session.get("cleanup")
    require(isinstance(detail, dict) and detail.get("ok") is True
            and detail.get("launched") is True and detail.get("problems") == []
            and detail.get("owned_alive_after") == [] and detail.get("engines_after") == []
            and detail.get("port_free_after") is True and isinstance(detail.get("stop"), dict)
            and not detail.get("stop_error") and not detail.get("port_check_error"),
            "daemon process/port evidence incomplete")
    command_rc = detail["stop"].get("stop_command")
    require(command_rc is None or (type(command_rc) is int and command_rc == 0),
            "stop command failed")
    port = detail.get("port")
    require(type(port) is int and 1 <= port <= 65535, "invalid engine port")
    start, ready, end = (instant(session.get(k)) for k in ("started", "ready_at", "ended"))
    require(start <= ready <= end, "invalid session interval")
    fields = {"schema", "observer_id", "task_id", "task_sha256", "session_sha256",
              "receipt_reference", "complete_slot_coverage", "owned_session_count",
              "preexisting_session", "slot_started", "slot_ended", "observed_at",
              "lease_free", "recovery_barrier_absent", "engines_absent", "port_free", "port"}
    require(observer.keys() == fields and observer["schema"] == "athena.settlement-observer/1",
            "observer schema mismatch")
    require(isinstance(observer["observer_id"], str) and bool(observer["observer_id"].strip())
            and observer["task_id"] == expected_task_id
            and observer["task_sha256"] == task_pin and observer["session_sha256"] == session_pin
            and observer["receipt_reference"] == expected_receipt_path
            and type(observer["port"]) is int and observer["port"] == port,
            "observer evidence binding mismatch")
    require(observer["complete_slot_coverage"] is True
            and type(observer["owned_session_count"]) is int and observer["owned_session_count"] == 1
            and observer["preexisting_session"] is False, "single-session coverage not declared")
    require(all(observer[k] is True for k in
                ("lease_free", "recovery_barrier_absent", "engines_absent", "port_free")),
            "machine clearance not declared")
    slot_start, slot_end, observed = (instant(observer[k]) for k in
                                      ("slot_started", "slot_ended", "observed_at"))
    require(slot_start <= start <= end <= slot_end <= observed,
            "observer interval does not cover session")
    # Tie the session to this task's lifetime: the slot contains the whole task, and the session ran
    # between the task's creation and its final update (which records the session cleanup).
    created, updated = instant(task.get("created")), instant(task.get("updated"))
    require(slot_start <= created <= start and end <= updated <= slot_end,
            "session or slot not within the task's lifetime")
    return {"status": "consistent_settlement_declarations_review_required",
            "task_id": expected_task_id, "task_sha256": task_pin,
            "session_sha256": session_pin, "observer_sha256": observer_pin,
            "cleanup_verified": False, "promotion_authorized": False,
            "limitations": ["Observer identity, complete slot coverage, physical machine state and custody are external.",
                            "Current task runner does not provide a complete multi-session receipt list.",
                            "No lease or recovery operation is authorized."]}
