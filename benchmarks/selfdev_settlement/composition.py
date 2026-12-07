"""Review-only composition with the separately reviewed selfdev task receipt API."""
from settlement import require, review
from task_receipt import review_task_receipt


def review_completed_slot(pack, baseline, candidate, *, task_raw, task_pin,
                          expected_task_id, session_raw, session_pin,
                          observer_raw, observer_pin, expected_receipt_path,
                          delivery_options):
    """Both reviewers consume the same externally pinned original task bytes.

    This temporary interface assumes the reviewed task_receipt module is
    available from the pinned dependency or eventual accepted combined tree.
    No partial success report is returned if either validator refuses.
    Neither validator is a source of execution or promotion authority.
    """
    require(isinstance(delivery_options, dict) and not
            ({"task_raw", "task_pin", "expected_task_id"} & delivery_options.keys()),
            "ambiguous common task receipt inputs")
    candidate_report = review_task_receipt(pack, baseline, candidate,
        task_raw=task_raw, task_pin=task_pin, expected_task_id=expected_task_id,
        **delivery_options)
    resource_report = review(task_raw, session_raw, observer_raw, task_pin=task_pin,
        session_pin=session_pin, observer_pin=observer_pin,
        expected_task_id=expected_task_id, expected_receipt_path=expected_receipt_path)
    require(candidate_report.get("status") == "delivery_review_required"
            and resource_report.get("status") == "consistent_settlement_declarations_review_required"
            and candidate_report.get("task_id") == resource_report.get("task_id") == expected_task_id
            and candidate_report.get("task_receipt_sha256") == resource_report.get("task_sha256") == task_pin
            and candidate_report.get("promotion_authorized") is False
            and resource_report.get("promotion_authorized") is False
            and candidate_report.get("cleanup_verified") is False
            and resource_report.get("cleanup_verified") is False,
            "incompatible review results")
    return {"status": "combined_evidence_review_required", "task_id": expected_task_id,
            "task_sha256": task_pin, "candidate": candidate_report,
            "settlement": resource_report, "cleanup_verified": False,
            "promotion_authorized": False, "execution_authorized": False}
