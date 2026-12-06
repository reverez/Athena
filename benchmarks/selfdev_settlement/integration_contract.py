"""Cross-PR contract test; CI verifies the exact dependency checkout first."""
import json
import os
import sys
import unittest
from pathlib import Path

dependency = Path(os.environ["SELFDEV_TASKPACK_CHECKOUT"]).resolve()
sys.path.insert(0, str(dependency / "benchmarks" / "selfdev_taskpack"))
# Use the runtime of the reviewed task-pack dependency, not an accidental
# import from the outer checkout. Combined-tree review remains necessary.
sys.path.insert(0, str(dependency))

from composition import review_completed_slot
from settlement import Invalid, sha
from taskpack import PackError
from test_task_receipt import fixture_receipt
from test_settlement import fixture as settlement_fixture


def encoded(value):
    return json.dumps(value).encode()


def example():
    p, b, c, options, task = fixture_receipt()
    simple_task, session, observer = settlement_fixture()
    task["session_cleanup"] = simple_task["session_cleanup"]
    expected_id = options.pop("expected_task_id")
    observer["task_id"] = expected_id
    return p, b, c, options, task, session, observer


def checked(p, b, c, options, task, session, observer, *, bind_observer=True, **changes):
    tb, sb = encoded(task), encoded(session)
    if bind_observer:
        observer = dict(observer, task_sha256=sha(tb), session_sha256=sha(sb))
    ob = encoded(observer)
    args = dict(task_raw=tb, task_pin=sha(tb), expected_task_id=observer["task_id"],
                session_raw=sb, session_pin=sha(sb), observer_raw=ob, observer_pin=sha(ob),
                expected_receipt_path=observer["receipt_reference"], delivery_options=options)
    args.update(changes)
    return review_completed_slot(p, b, c, **args)


class CompositionTests(unittest.TestCase):
    def test_both_reviews_share_exact_receipt(self):
        result = checked(*example())
        self.assertEqual(result["status"], "combined_evidence_review_required")
        self.assertEqual(result["candidate"]["task_receipt_sha256"], result["task_sha256"])
        self.assertEqual(result["settlement"]["task_sha256"], result["task_sha256"])
        for key in ("cleanup_verified", "promotion_authorized", "execution_authorized"):
            self.assertFalse(result[key])

    def test_correct_delivery_does_not_excuse_bad_settlement(self):
        p, b, c, options, task, session, observer = example()
        session["lease_released"] = False
        with self.assertRaises(Invalid):
            checked(p, b, c, options, task, session, observer)

    def test_clean_settlement_does_not_excuse_bad_verification(self):
        p, b, c, options, task, session, observer = example()
        task["steps"][3]["result"]["all_passed"] = False
        with self.assertRaises(PackError):
            checked(p, b, c, options, task, session, observer)

    def test_stale_observer_even_when_task_still_valid(self):
        p, b, c, options, task, session, observer = example()
        observer.update(task_sha256=sha(encoded(task)), session_sha256=sha(encoded(session)))
        task["updated"] = "2026-12-06T15:12:00+00:00"
        with self.assertRaises(Invalid):
            checked(p, b, c, options, task, session, observer, bind_observer=False)

    def test_cannot_override_shared_task_identity_or_bytes(self):
        p, b, c, options, task, session, observer = example()
        for key in ("task_raw", "task_pin", "expected_task_id"):
            with self.assertRaises(Invalid):
                checked(p, b, c, options | {key: "alternate"}, task, session, observer)


if __name__ == "__main__":
    unittest.main()
