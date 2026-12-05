"""Hidden checks for library-fines. Never copied into the agent's workspace."""
import sys
from datetime import date

from loans import make_loan

passed, failed = 0, []
TODAY = date(2026, 6, 1)


def check(note, fn):
    global passed
    try:
        fn()
        passed += 1
    except Exception as e:  # noqa: BLE001 - every check is independent
        failed.append(f"{note}: {e!r}")


def eq(get, want, note):
    def fn():
        got = get()
        assert got == want, (got, want)
    check(note, fn)


def fine(kind, due, returned=None, today=TODAY):
    from loans.fines import fine_cents
    return fine_cents(make_loan("x", "p", kind, due, returned), today)


def report(loans, today=TODAY):
    from loans import overdue_report
    return overdue_report(loans, today)


L = make_loan
eq(lambda: fine("book", "2026-05-01", "2026-05-03"), 0, "book 2 days late is in the grace period")
eq(lambda: fine("book", "2026-05-01", "2026-05-04"), 75, "book 3 days late charges all 3 days")
eq(lambda: fine("dvd", "2026-05-01", "2026-05-02"), 100, "dvd has no grace period")
eq(lambda: fine("book", "2026-01-01", "2026-05-01"), 2000, "book fine capped at 2000")
eq(lambda: fine("dvd", "2026-05-01", "2026-05-31"), 2000, "dvd fine capped at 2000")
eq(lambda: fine("dvd", "2026-05-25"), 700, "item still out is charged up to today")
eq(lambda: fine("dvd", "2026-06-05"), 0, "item still out, not yet due")


def _unknown_kind():
    try:
        fine("cd", "2026-05-01", "2026-05-09")
    except ValueError as e:
        assert str(e) == "unknown item kind: cd", str(e)
    else:
        raise AssertionError("no ValueError")


check("unknown kind message", _unknown_kind)
eq(lambda: report([L("a", "bo", "book", "2026-05-01", "2026-05-04")]), ["bo: 1 item, $0.75"],
   "singular item and two cent digits")
eq(lambda: report([L("a", "cy", "dvd", "2026-05-01", "2026-05-21"), L("b", "bo", "dvd", "2026-05-01", "2026-05-31"),
                   L("c", "cy", "book", "2026-05-01", "2026-05-02")]),
   ["bo: 1 item, $20.00", "cy: 1 item, $20.00"], "equal totals by name; zero-fine loan not counted")
eq(lambda: report([L("a", "zed", "dvd", "2026-05-01", "2026-05-03"), L("b", "Max", "dvd", "2026-05-01", "2026-05-02"),
                   L("c", "amy", "dvd", "2026-05-01", "2026-05-03"), L("d", "Bob", "dvd", "2026-05-01", "2026-05-03")]),
   ["Bob: 1 item, $2.00", "amy: 1 item, $2.00", "zed: 1 item, $2.00", "Max: 1 item, $1.00"],
   "largest total first, ties in case-sensitive name order")
eq(lambda: report(x for x in [L("a", "bo", "dvd", "2026-05-01", "2026-05-03"),
                              L("b", "al", "book", "2026-05-01", "2026-05-02")]),
   ["bo: 1 item, $2.00"], "generator input; borrower with zero total omitted")


def _module_exists():
    import loans.report  # noqa: F401


check("loans/report.py exists", _module_exists)
for line in failed:
    print("FAIL", line)
print(f"{passed}/{passed + len(failed)} hidden checks passed")
sys.exit(1 if failed else 0)
