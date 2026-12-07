"""Review-only bridge from actual task.json shape to the delivery contract."""
import json
import re

from delivery import read_json, require, review_delivery
from taskpack import sha, matches, SHA, pack_digest
from hermeslab import workflows

TASK_ID = re.compile(r"t-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}")
MUTABLE = {"status", "attempts", "model", "route_reason", "started", "finished",
           "result", "feedback", "model_override", "notes"}
# Every top-level key the native runtime writes into task.json. Anything else (for example an
# "applied_to_source" claim) is refused rather than ignored.
TASK_KEYS = frozenset(("schema", "id", "created", "updated", "objective", "workflow", "mode", "source",
                       "workspace", "source_copy", "acceptance", "criteria", "permissions",
                       "independent_check", "status", "runner", "steps", "result", "error",
                       "approved_gates", "awaiting_gate", "session_cleanup", "warnings"))


def same(a, b):
    """Type-strict equality: canonical digests distinguish 0/False, 1/True and 1/1.0."""
    try:
        return pack_digest(a) == pack_digest(b)
    except (TypeError, ValueError):
        return False


def review_task_receipt(pack, baseline, candidate, *, pack_options, draft,
                        expected_draft_sha256, expected_candidate_inventory_sha256,
                        runtime_candidate_sha256, task_raw, task_pin, expected_task_id,
                        expected_python_executable, delivery_artifacts, delivery_pins):
    """Consume externally pinned final task bytes; do not read live task state.

    The reviewer owns the receipt, observed workspace, interpreter identity and
    private reference. Task completion is not proof of cleanup, origin, actual
    isolation or authorization. Never submit, apply or run anything here.
    """
    require(type(task_raw) is bytes and 0 < len(task_raw) <= 4 * 1024 * 1024
            and matches(SHA, task_pin) and sha(task_raw) == task_pin,
            "task receipt byte pin mismatch")
    require(matches(TASK_ID, expected_task_id), "invalid expected task ID")
    task = read_json(task_raw)
    require(isinstance(task, dict) and task.get("id") == expected_task_id
            and type(task.get("schema")) is int and task["schema"] == 1,
            "task identity mismatch")
    require(set(task) <= TASK_KEYS, "unexpected task fields:" + ",".join(sorted(set(task) - TASK_KEYS)))
    require(task.get("status") == "done" and "runner" in task and task["runner"] is None
            and task.get("error") is None and not task.get("warnings"),
            "task not settled successfully")
    final = task.get("result")
    require(isinstance(final, dict) and final.get("verified") is True
            and not final.get("warnings"), "final verification incomplete")
    require(isinstance(draft, dict) and matches(SHA, expected_draft_sha256)
            and pack_digest(draft) == expected_draft_sha256, "draft pin mismatch")
    for key in ("objective", "workflow", "mode", "acceptance", "criteria", "permissions"):
        require(key in draft and key in task and same(task[key], draft[key]), "task draft mismatch:" + key)
    require(task["mode"] == "supervised" and task["workflow"] == "feature",
            "unsupported workflow")
    gates = task.get("approved_gates")
    require(isinstance(gates, list) and gates == ["decomposition"] and task.get("awaiting_gate") is None,
            "approved gates must be exactly the declared decomposition review")
    copied = task.get("source_copy")
    require(isinstance(copied, dict) and copied.get("skipped_large") == [],
            "the native copy skipped source files")
    private = pack_options.get("private_reference") if isinstance(pack_options, dict) else None
    require(isinstance(private, dict) and matches(SHA, private.get("evaluator_sha256")),
            "private evaluator reference required")
    require(same(task.get("independent_check"), {"sha256": private["evaluator_sha256"]}),
            "task evaluator pin mismatch")
    expected_steps = workflows.with_independent_check(draft["steps"])
    steps = task.get("steps")
    require(isinstance(steps, list) and len(steps) == len(expected_steps),
            "task step shape mismatch")
    by_id = {}
    for step, expected in zip(steps, expected_steps):
        require(isinstance(step, dict), "malformed task step")
        # Compare all immutable fields, including absence of unexpected semantic
        # fields. Dynamic runner metadata is not an authorization mechanism.
        require(same({k: v for k, v in step.items() if k not in MUTABLE},
                     {k: v for k, v in expected.items() if k not in MUTABLE}),
                "step contract mismatch:" + expected["id"])
        require(not step.get("model_override"), "model override outside the reviewed routing:" + expected["id"])
        require(step.get("status") == "done" and type(step.get("attempts")) is int
                and 1 <= step["attempts"] <= expected["max_attempts"],
                "step unfinished or attempt cap exceeded:" + expected["id"])
        by_id[step["id"]] = step
    public = by_id["verify"].get("result")
    require(isinstance(public, dict) and public.get("all_passed") is True
            and isinstance(public.get("commands"), list)
            and len(public["commands"]) == len(draft["acceptance"]),
            "public verification incomplete")
    require(isinstance(expected_python_executable, str) and bool(expected_python_executable)
            and "\x00" not in expected_python_executable, "missing reviewer interpreter pin")
    for row, check in zip(public["commands"], draft["acceptance"]):
        expected_command = [expected_python_executable, *check["command"][1:]]
        require(isinstance(row, dict) and row.get("command") == expected_command
                and type(row.get("returncode")) is int and row["returncode"] == 0
                and row.get("timed_out") is False and row.get("cancelled") is False,
                "public check failed or command mismatch")
    verdict = by_id["independent-verify"].get("result")
    require(isinstance(verdict, dict) and verdict.get("reason") is None,
            "independent verifier result missing or failed")
    require(isinstance(delivery_artifacts, dict)
            and delivery_artifacts.keys() == {"changes.patch", "changed-files.json"}
            and isinstance(delivery_pins, dict) and delivery_pins.keys() == delivery_artifacts.keys(),
            "unexpected native delivery artifacts")
    # Extract the actual step result from the externally pinned raw task bytes;
    # the derived JSON is a reviewer-side projection, not a native artifact.
    verdict_raw = json.dumps(verdict, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True, allow_nan=False).encode("ascii")
    report = review_delivery(pack, baseline, candidate, pack_options=pack_options,
        draft=draft, expected_draft_sha256=expected_draft_sha256,
        expected_candidate_inventory_sha256=expected_candidate_inventory_sha256,
        runtime_candidate_sha256=runtime_candidate_sha256,
        artifacts={**delivery_artifacts, "independent-result.json": verdict_raw},
        artifact_pins={**delivery_pins, "independent-result.json": sha(verdict_raw)})
    delivered = by_id["deliver"].get("result")
    require(isinstance(delivered, dict) and type(delivered.get("changed_files")) is int
            and delivered["changed_files"] == len(report["changed_paths"])
            and type(delivered.get("patch_bytes")) is int
            and delivered["patch_bytes"] == len(delivery_artifacts["changes.patch"].replace(b"\r\n", b"\n")),
            "delivery receipt count mismatch")
    return {**report, "task_id": expected_task_id, "task_receipt_sha256": task_pin,
            "cleanup_verified": False,
            "remaining": ["independent actual receipt and workspace custody",
                          "runtime cleanup and lease settlement review",
                          "owner-approved promotion and final integrated regression"]}
