"""Hidden checks for sensor-refactor. Never copied into the agent's workspace."""
import importlib
import sys

passed, failed = 0, []


def check(note, fn):
    global passed
    try:
        fn()
        passed += 1
    except Exception as e:  # noqa: BLE001 - every check is independent
        failed.append(f"{note}: {e!r}")


def raises(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("no ValueError")


def eq(get, want, note):
    def fn():
        got = get()
        assert got == want, (got, want)
    check(note, fn)


def S():
    return importlib.import_module("sensors")


eq(lambda: S().average_celsius([]), None, "average of nothing is None")
eq(lambda: S().average_celsius(x for x in [(10, "C"), (30, " c ")]), 20.0, "generator, padded unit")
eq(lambda: S().average_celsius([(0, "C"), (1, "C"), (1, "C")]), 0.67, "rounded to 2 decimals")
eq(lambda: S().alerts_for([], 0), [], "alerts on nothing")
eq(lambda: S().alerts_for([(25, "C"), (25.01, "C")], 25), [1], "strictly above the limit")
eq(lambda: S().alerts_for(iter([(300, "K"), (0, "K")]), 0), [0], "kelvin alerts, iterator input")
eq(lambda: S().to_celsius(32, "F"), 0.0, "to_celsius exported from package")
check("unknown unit in average raises", lambda: raises(lambda: S().average_celsius([(1, "C"), (1, "X")])))
check("below absolute zero raises (K)", lambda: raises(lambda: S().to_celsius(-1, "K")))
check("below absolute zero raises (F) in alerts", lambda: raises(lambda: S().alerts_for([(-500, "F")], 0)))
eq(lambda: S().to_celsius(-273.15, "C"), -273.15, "absolute zero itself is allowed")


def _no_mutation():
    src = [(20, "C"), (68, "F")]
    before = list(src)
    S().average_celsius(src)
    S().alerts_for(src, 0)
    assert src == before


check("inputs not mutated", _no_mutation)


def _single_source():
    """Replace to_celsius everywhere it can be referenced; both modules must follow the stand-in."""
    convert = importlib.import_module("sensors.convert")
    readings = importlib.import_module("sensors.readings")
    alerts = importlib.import_module("sensors.alerts")
    original = convert.to_celsius
    patched = []

    def stand_in(value, unit):
        return 1000.0

    try:
        for mod in (convert, readings, alerts):
            if getattr(mod, "to_celsius", None) is original:
                setattr(mod, "to_celsius", stand_in)
                patched.append(mod)
        assert readings.average_celsius([(1, "C"), (2, "F")]) == 1000.0, "readings.py does its own conversion"
        assert alerts.alerts_for([(1, "C"), (2, "K")], 999) == [0, 1], "alerts.py does its own conversion"
    finally:
        for mod in patched:
            setattr(mod, "to_celsius", original)


check("both modules convert only through to_celsius", _single_source)
for line in failed:
    print("FAIL", line)
print(f"{passed}/{passed + len(failed)} hidden checks passed")
sys.exit(1 if failed else 0)
