import json
import unittest

from settlement import Invalid, review, sha

REF = "C:/scratch/session/receipt.json"
ID = "t-20261206-151000-abcd"


def raw(value):
    return json.dumps(value).encode()


def fixture():
    task = {"id": ID, "schema": 1, "status": "done", "runner": None, "error": None,
            "result": {"verified": True, "warnings": []},
            "session_cleanup": {"status": "stopped", "ok": True, "receipt": REF, "abort": None}}
    session = {"receipt_written": True, "cleanup_ok": True, "lease_released": True,
               "recovery_required": False, "cleanup_problems": [], "warnings": [], "abort": None,
               "telemetry_errors": [], "started": "2026-12-06T15:10:00+00:00",
               "ready_at": "2026-12-06T15:10:01+00:00", "ended": "2026-12-06T15:11:00+00:00",
               "cleanup": {"ok": True, "launched": True, "problems": [], "port": 18080,
                           "owned_alive_after": [], "engines_after": [], "port_free_after": True,
                           "stop": {"stop_command": 0}, "stop_error": None}}
    observer = {"schema": "athena.settlement-observer/1", "observer_id": "reviewer",
                "task_id": ID, "receipt_reference": REF, "complete_slot_coverage": True,
                "owned_session_count": 1, "preexisting_session": False, "port": 18080,
                "slot_started": "2026-12-06T15:09:00+00:00",
                "slot_ended": "2026-12-06T15:11:01+00:00",
                "observed_at": "2026-12-06T15:11:02+00:00",
                "lease_free": True, "recovery_barrier_absent": True,
                "engines_absent": True, "port_free": True}
    return task, session, observer


def check(t, s, o, **overrides):
    tb, sb = raw(t), raw(s)
    ob = raw(dict(o, task_sha256=sha(tb), session_sha256=sha(sb)))
    kwargs = dict(task_pin=sha(tb), session_pin=sha(sb), observer_pin=sha(ob),
                  expected_task_id=ID, expected_receipt_path=REF)
    return review(tb, sb, ob, **(kwargs | overrides))


class SettlementTests(unittest.TestCase):
    def test_consistent_declarations_never_authorize(self):
        result = check(*fixture())
        self.assertEqual(result["status"], "consistent_settlement_declarations_review_required")
        self.assertFalse(result["cleanup_verified"])
        self.assertFalse(result["promotion_authorized"])

    def test_external_pins_and_identity(self):
        for patch in ({"task_pin": "a"*64}, {"session_pin": "a"*64},
                      {"observer_pin": "a"*64}, {"expected_receipt_path": "other"}):
            with self.assertRaises(Invalid):
                check(*fixture(), **patch)

    def test_final_task_state(self):
        for patch in ({"status": "failed"}, {"runner": {"pid": 1}},
                      {"result": {"verified": False}}, {"session_cleanup": {"ok": True}}):
            t, s, o = fixture()
            with self.assertRaises(Invalid):
                check(t | patch, s, o)

    def test_pre_release_and_recovery(self):
        for patch in ({"lease_released": "after this receipt"}, {"lease_released": 1},
                      {"recovery_required": True}, {"receipt_written": False},
                      {"recovery_barrier": "barrier"}, {"abort": "RAM"},
                      {"warnings": ["warning"]}, {"telemetry_errors": ["missing"]}):
            t, s, o = fixture()
            with self.assertRaises(Invalid):
                check(t, s | patch, o)

    def test_cleanup_details(self):
        for patch in ({"owned_alive_after": [{"pid": 1}]}, {"engines_after": ["engine"]},
                      {"port_free_after": False}, {"launched": False}, {"stop": None},
                      {"stop": {"stop_command": False}}):
            t, s, o = fixture()
            s["cleanup"].update(patch)
            with self.assertRaises(Invalid):
                check(t, s, o)

    def test_complete_slot_and_clearance(self):
        for patch in ({"owned_session_count": 2}, {"owned_session_count": True},
                      {"complete_slot_coverage": False}, {"preexisting_session": True},
                      {"lease_free": False}, {"recovery_barrier_absent": False},
                      {"port": 18081}, {"engines_absent": False}):
            t, s, o = fixture()
            with self.assertRaises(Invalid):
                check(t, s, o | patch)

    def test_time_coverage(self):
        for patch in ({"slot_started": "2026-12-06T15:10:01+00:00"},
                      {"slot_ended": "2026-12-06T15:10:59+00:00"},
                      {"observed_at": "2026-12-06T15:11:00+00:00"},
                      {"observed_at": "2026-12-06T15:11:02"}):
            t, s, o = fixture()
            with self.assertRaises(Invalid):
                check(t, s, o | patch)


if __name__ == "__main__":
    unittest.main()
