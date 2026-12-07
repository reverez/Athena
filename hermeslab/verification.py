"""Run and validate assertion receipts for pinned, owner-reviewed unittest suites."""
import hashlib
import json
import os
import runpy
import sys
import unittest
from collections import Counter
from functools import wraps
from pathlib import Path
from types import SimpleNamespace

FORMAT = "unittest-v1"
RECEIPT = "independent-assertions.json"
MAX_CHECKS = 256
MAX_RECEIPT_BYTES = 1024 * 1024
OUTCOMES = {"passed", "failure", "error", "skipped", "expected-failure", "unexpected-success", "no-assertions"}
ASSERTION_METHODS = tuple(name for name in dir(unittest.TestCase) if name.startswith("assert"))


class Results(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.outcomes = {}
        self.assertions = Counter()

    def startTest(self, test):
        super().startTest(test)
        for name in ASSERTION_METHODS:
            setattr(test, name, self._track(test.id(), getattr(test, name)))

    def _track(self, test_id, assertion):
        @wraps(assertion)
        def check(*args, **kwargs):
            result = assertion(*args, **kwargs)
            if result is None:
                self.assertions[test_id] += 1
            return result
        return check

    def addSuccess(self, test):
        outcome = "passed" if self.assertions[test.id()] else "no-assertions"
        self.outcomes[test.id()] = (outcome, "")
        super().addSuccess(test)

    def addFailure(self, test, err):
        self.outcomes[test.id()] = ("failure", self._exc_info_to_string(err, test)[-2000:])
        super().addFailure(test, err)

    def addError(self, test, err):
        self.outcomes[test.id()] = ("error", self._exc_info_to_string(err, test)[-2000:])
        super().addError(test, err)

    def addSkip(self, test, reason):
        # Skips of subtests are charged to their parent.
        case = getattr(test, "test_case", test)
        self.outcomes[case.id()] = ("skipped", str(reason)[:2000])
        super().addSkip(test, reason)

    def addExpectedFailure(self, test, err):
        self.outcomes[test.id()] = ("expected-failure", self._exc_info_to_string(err, test)[-2000:])
        super().addExpectedFailure(test, err)

    def addUnexpectedSuccess(self, test):
        self.outcomes[test.id()] = ("unexpected-success", "")
        super().addUnexpectedSuccess(test)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.outcomes[test.id()] = ("failure", self._exc_info_to_string(err, test)[-2000:])
        super().addSubTest(test, subtest, err)


def test_ids(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from test_ids(test)
        else:
            yield test.id()


def evaluate(script, output, binding):
    # Do not run a verifier's __main__ or interpret its console output.
    sys.path.append(os.getcwd())
    module = SimpleNamespace(**runpy.run_path(script, run_name="reviewed_checks"))
    suite = unittest.defaultTestLoader.loadTestsFromModule(module)
    ids = list(test_ids(suite))
    if not 0 < len(ids) <= MAX_CHECKS or len(set(ids)) != len(ids):
        return 1
    result = Results()
    suite.run(result)
    observed = [{"id": name, "expected": "passed", "observed": outcome, "detail": detail,
                 "assertions": result.assertions[name]}
                for name, (outcome, detail) in result.outcomes.items()]
    record = {"format": FORMAT, "binding": binding, "collected": ids,
              "executed": result.testsRun, "checks": observed}
    output.write_text(json.dumps(record), encoding="utf-8")
    return int(not passed(record))


def read_receipt(path, binding):
    """Read bounded evaluator output and check its identity and assertion inventory."""
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_RECEIPT_BYTES + 1)
        if not 0 < len(raw) <= MAX_RECEIPT_BYTES:
            return None, None
        record = json.loads(raw)
        if not isinstance(record, dict) or record.get("format") != FORMAT or record.get("binding") != binding:
            return None, None
        ids, checks, executed = record.get("collected"), record.get("checks"), record.get("executed")
        if (not isinstance(ids, list) or not 0 < len(ids) <= MAX_CHECKS or
                any(not isinstance(name, str) or not name for name in ids) or len(set(ids)) != len(ids) or
                not isinstance(checks, list) or len(checks) > MAX_CHECKS * 2 or
                type(executed) is not int or not 0 <= executed <= len(ids)):
            return None, None
        if any(not isinstance(check, dict) or not isinstance(check.get("id"), str) or not check["id"] or
               check.get("expected") != "passed" or not isinstance(check.get("observed"), str) or
               check["observed"] not in OUTCOMES or not isinstance(check.get("detail"), str) or
               type(check.get("assertions")) is not int or check["assertions"] < 0 for check in checks):
            return None, None
        if len({check["id"] for check in checks}) != len(checks):
            return None, None
        return record, hashlib.sha256(raw).hexdigest()
    except (OSError, ValueError, RecursionError):
        return None, None


def passed(record):
    return (record is not None and record["executed"] == len(record["collected"]) and
            {check["id"] for check in record["checks"]} == set(record["collected"]) and
            all(check["observed"] == "passed" and check["assertions"] > 0 for check in record["checks"]))


def execution_passed(result):
    cleanup = result.get("cleanup")
    return (type(result.get("returncode")) is int and result["returncode"] == 0
            and result.get("timed_out") is False and result.get("cancelled") is False
            and isinstance(cleanup, dict) and cleanup.get("ok") is True
            and cleanup.get("status") in ("empty", "terminated"))


def counts(record):
    return {"collected": len(record["collected"]), "executed": record["executed"],
            **{outcome: sum(c["observed"] == outcome for c in record["checks"]) for outcome in sorted(OUTCOMES)}}


def failure_reason(result, record):
    if result.get("timed_out") is True:
        return "independent verifier timed out"
    if result.get("cancelled") is True:
        return "independent verification cancelled"
    if record is None:
        return "independent assertion receipt missing or invalid"
    if not passed(record):
        summary = counts(record)
        return (f"independent checks incomplete: {summary['passed']}/{summary['collected']} passed, "
                f"{summary['skipped']} skipped, {summary['failure']} failed, {summary['error']} errors, "
                f"{summary['no-assertions']} missing assertions")
    return "independent subprocess or cleanup status did not confirm success"


if __name__ == "__main__":
    raise SystemExit(evaluate(sys.argv[1], Path(sys.argv[2]), json.loads(sys.argv[3])))
