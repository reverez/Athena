"""Hidden checks for room-booking. Never copied into the agent's workspace."""
import sys

passed, failed = 0, []


def check(note, fn):
    global passed
    try:
        fn()
        passed += 1
    except Exception as e:  # noqa: BLE001 - every check is independent
        failed.append(f"{note}: {e!r}")


def raises(exc, message, fn):
    try:
        fn()
    except exc as e:
        assert str(e) == message, (str(e), message)
    else:
        raise AssertionError(f"no {exc.__name__}")


def ledger(**rooms):
    from booking import Ledger
    return Ledger(rooms or {"Atlas": 6, "Birch": 4})


def _span_type():
    from booking import Span, parse_span
    span = parse_span("09:00-10:30")
    assert type(span) is Span and (span.start, span.end) == (540, 630)
    assert not isinstance(span, tuple)


def _not_indexable():
    from booking import parse_span
    span = parse_span("09:00-10:30")
    for attempt in (lambda: span[0], lambda: tuple(span)):
        try:
            attempt()
        except TypeError:
            continue
        raise AssertionError("a Span must not support indexing or unpacking")


def _frozen():
    from booking import parse_span
    span = parse_span("09:00-10:30")
    try:
        span.start = 0
    except AttributeError:
        return
    raise AssertionError("Span is not frozen")


def _bad(text):
    def fn():
        from booking import parse_span
        raises(ValueError, f"bad span: {text!r}", lambda: parse_span(text))
    return fn


def _spaces():
    from booking import Span, parse_span
    assert parse_span("  09:00 - 10:00 ") == Span(540, 600)


def _midnight_end():
    from booking import Span, parse_span
    assert parse_span("22:30-24:00") == Span(1350, 1440)
    assert str(Span(0, 1440)) == "00:00-24:00"


def _str():
    from booking import parse_span
    assert str(parse_span("09:05-10:00")) == "09:05-10:00"


def _overlaps():
    from booking import Span
    a, b = Span(540, 600), Span(600, 660)
    assert not a.overlaps(b) and not b.overlaps(a), "touching spans do not overlap"
    assert Span(500, 700).overlaps(a) and a.overlaps(Span(500, 700)), "nested"
    assert a.overlaps(Span(599, 601)), "one shared minute"


def _capacity():
    lg = ledger()
    assert lg.book("Birch", "09:00-10:00", 4) == 1, "people may equal capacity"
    raises(Exception, "over capacity: 7 > 6", lambda: lg.book("Atlas", "09:00-10:00", 7))


def _error_kinds_and_order():
    from booking import BookingError
    lg = ledger()
    raises(BookingError, "unknown room: 'Cedar'", lambda: lg.book("Cedar", "nonsense", 0))
    raises(ValueError, "bad span: 'nonsense'", lambda: lg.book("Atlas", "nonsense", 0))
    raises(BookingError, "bad people count: 0", lambda: lg.book("Atlas", "09:00-10:00", 0))


def _touching_and_lowest_clash():
    from booking import BookingError
    lg = ledger()
    assert lg.book("Atlas", "10:00-11:00", 2) == 1
    assert lg.book("Atlas", "09:00-10:00", 2) == 2, "touching bookings are allowed"
    assert lg.book("Birch", "09:30-10:30", 2) == 3, "other rooms are independent"
    raises(BookingError, "overlaps booking 1", lambda: lg.book("Atlas", "09:30-10:30", 2))


def _cancel_frees():
    lg = ledger()
    lg.book("Atlas", "09:00-10:00", 2)
    lg.book("Atlas", "10:00-11:00", 2)
    lg.cancel(1)
    assert lg.book("Atlas", "09:00-10:00", 3) == 3, "the cancelled time is free and ids are not reused"


def _cancel_unknown():
    from booking import BookingError
    lg = ledger()
    lg.book("Atlas", "09:00-10:00", 2)
    lg.cancel(1)
    raises(BookingError, "no booking 1", lambda: lg.cancel(1))
    raises(BookingError, "no booking 9", lambda: lg.cancel(9))


def _span_object():
    from booking import Span
    lg = ledger()
    from booking import BookingError, day_report
    assert lg.book("Atlas", Span(540, 600), 2) == 1
    raises(BookingError, "overlaps booking 1", lambda: lg.book("Atlas", "09:30-10:30", 2))
    assert day_report(lg) == "Atlas 09:00-10:00 2 people (#1)"


def _report():
    from booking import day_report
    lg = ledger()
    lg.book("Birch", "13:00-14:00", 1)
    lg.book("Atlas", "11:00-12:00", 3)
    lg.book("Atlas", "09:05-10:00", 2)
    lg.book("Birch", "08:00-09:00", 4)
    lg.cancel(4)
    assert day_report(lg) == ("Atlas 09:05-10:00 2 people (#3)\n"
                              "Atlas 11:00-12:00 3 people (#2)\n"
                              "Birch 13:00-14:00 1 person (#1)")
    lg.cancel(1)
    lg.cancel(2)
    lg.cancel(3)
    assert day_report(lg) == ""


check("parse_span returns a Span, importable from booking", _span_type)
check("a Span is not indexable or unpackable", _not_indexable)
check("a Span is frozen", _frozen)
check("spaces around the text and the dash are ignored", _spaces)
check("24:00 is allowed as an end", _midnight_end)
check("24:00 is not a start", _bad("24:00-24:00"))
check("hours need two digits", _bad("9:00-10:00"))
check("minutes stop at 59", _bad("09:60-10:30"))
check("end must be after start", _bad("10:00-10:00"))
check("str(span) is zero-padded", _str)
check("overlap is half-open and symmetric", _overlaps)
check("capacity is inclusive; exact over-capacity message", _capacity)
check("error kinds, messages and order", _error_kinds_and_order)
check("touching bookings allowed; lowest clashing id", _touching_and_lowest_clash)
check("cancel frees the slot; ids never reused", _cancel_frees)
check("cancel of an unbooked id", _cancel_unknown)
check("book accepts a Span", _span_object)
check("report sorted by room, start; singular; empty", _report)
for line in failed:
    print("FAIL", line)
print(f"{passed}/{passed + len(failed)} hidden checks passed")
sys.exit(1 if failed else 0)
