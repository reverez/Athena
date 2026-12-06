"""Hidden checks for ticket-quote. Never copied into the agent's workspace."""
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


def raises(get, message, note):
    def fn():
        try:
            get()
        except ValueError as e:
            assert str(e) == message, str(e)
        else:
            raise AssertionError("no ValueError")
    check(note, fn)


def P(text):
    from tickets.order import parse_order
    return parse_order(text)


def Q(order, day="mon"):
    from tickets import quote
    return quote(order, day)


eq(lambda: list(P("1 child  # kid\n\n  2 Adult \n# note only\n").items()), [("child", 1), ("adult", 2)],
   "comments, blanks, case, whitespace, first-appearance order")
eq(lambda: P("2 adult\n1 senior\n3 ADULT\n"), {"adult": 5, "senior": 1}, "repeated type counts are added")
raises(lambda: P("1 adult\n\n# c\n0 child\n"), "line 4: bad count", "zero count; blank and comment lines counted")
raises(lambda: P("-1 adult\n"), "line 1: bad count", "negative count")
raises(lambda: P("1 Student\n"), "line 1: unknown ticket type student", "unknown type message in lower case")
raises(lambda: P("1 adult extra\n"), "line 1: bad line", "three words is a bad line")
eq(lambda: Q({"adult": 4, "child": 5}), 6600, "family deal applied twice, extra child at normal price")
eq(lambda: Q({"senior": 2}, "tue"), 910, "senior tuesday price")
eq(lambda: Q({"adult": 10}), 10800, "group discount at exactly 10 tickets")
eq(lambda: Q({"adult": 3, "child": 2, "senior": 5}, "tue"), 5828,
   "group discount after family deal and tuesday price, rounded down")
eq(lambda: Q({"adult": 9, "senior": 1}, "tue"), 10130, "discount of 1125.5 rounds down")
raises(lambda: Q({"adult": 21}), "too many tickets", "more than 20 tickets")
eq(lambda: Q({}), 0, "empty order costs 0")
raises(lambda: Q({"adult": 1}, "Mon"), "bad day: Mon", "day must be exact lower case")


def _module_exists():
    import tickets.pricing  # noqa: F401


check("tickets/pricing.py exists", _module_exists)
for line in failed:
    print("FAIL", line)
print(f"{passed}/{passed + len(failed)} hidden checks passed")
sys.exit(1 if failed else 0)
