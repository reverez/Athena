"""Hidden checks for meter-billing. Never copied into the agent's workspace."""
import datetime
from decimal import Decimal
import sys

passed, failed = 0, []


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


def error_starts(text, prefix, note):
    def fn():
        from billing import parse_readings
        try:
            parse_readings(text)
        except ValueError as e:
            assert str(e).startswith(prefix), str(e)
            return
        raise AssertionError("no ValueError")
    check(note, fn)


def usage(text):
    from billing import parse_readings, usage_by_meter
    return usage_by_meter(parse_readings(text))


def charge(kwh):
    from billing import charge as c
    return c(kwh)


def invoice(text):
    from billing import invoice as i
    return i(text)


def _comments_and_line_numbers():
    from billing import parse_readings
    rs = parse_readings("# header\n\nA,2026-01-01,1\n   # indented comment\nA,2026-01-02,3\n")
    assert [(r.meter, r.day, r.value) for r in rs] == [("A", datetime.date(2026, 1, 1), 1),
                                                       ("A", datetime.date(2026, 1, 2), 3)], rs


check("comment and blank lines are skipped", _comments_and_line_numbers)
error_starts("# c\n\nA,2026-01-01,1\nA,2026-13-01,2\n", "line 4: ", "bad date error counts comment/blank lines")
error_starts("A,2026-01-01,-5\n", "line 1: ", "negative value is rejected with a line number")
error_starts("A,2026-01-01,1\nA,2026-01-02,12.5\n", "line 2: ", "non-integer value is rejected with a line number")
error_starts("A,2026-01-01,1\n ,2026-01-02,3\n", "line 2: ", "empty meter id is rejected with a line number")
error_starts("A,2026-01-01,1\nB,2026-01-01,1\nA,2026-01-01,2\n", "line 3: duplicate reading",
             "duplicate meter/day names the second line")
eq(lambda: usage("A,2026-01-01,1\na,2026-01-01,5\nA,2026-01-02,4\n"), {"A": 3, "a": 0},
   "meter ids are case-sensitive")
eq(lambda: usage("A,2026-03-01,300\nA,2026-01-01,100\nA,2026-02-01,180\n"), {"A": 200},
   "readings are taken in day order, not input order")
eq(lambda: usage("A,2026-01-01,99950\nA,2026-02-01,30\nA,2026-03-01,80\n"), {"A": 130},
   "register rollover 99999 -> 0")
eq(lambda: usage("A,2026-01-01,500\n"), {"A": 0}, "single reading used 0 kWh")
eq(lambda: (charge(0), charge(100), charge(300)), (Decimal("5.00"), Decimal("25.00"), Decimal("75.00")),
   "standing charge and exact tier boundaries")
eq(lambda: charge(301), Decimal("75.32"), "third tier is marginal")
eq(lambda: charge(302), Decimal("75.64"), "75.635 rounds half up to 75.64")
eq(lambda: charge(50).as_tuple().exponent, -2, "charge is a Decimal quantized to cents")
eq(lambda: invoice("b,2026-01-01,99990\nA,2026-01-01,0\nb,2026-02-01,10\nA,2026-02-01,302\n"),
   ["A: 302 kWh, $75.64", "b: 20 kWh, $9.00"], "invoice sorted by meter id across modules")
for line in failed:
    print("FAIL", line)
print(f"{passed}/{passed + len(failed)} hidden checks passed")
sys.exit(1 if failed else 0)
