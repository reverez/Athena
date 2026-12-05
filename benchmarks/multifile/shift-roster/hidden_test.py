"""Hidden checks for shift-roster. Never copied into the agent's workspace."""
import sys

from roster import parse_shift

passed, failed = 0, []


def check(note, fn):
    global passed
    try:
        fn()
        passed += 1
    except Exception as e:  # noqa: BLE001 - every check is independent
        failed.append(f"{note}: {e!r}")


def fc(shifts):
    from roster import find_conflicts
    return find_conflicts(shifts)


def eq(get, want, note):
    def fn():
        got = get()
        assert got == want, (got, want)
    check(note, fn)


S = parse_shift
eq(lambda: fc([]), [], "empty")
eq(lambda: fc([S("a", 0, "08:00", "12:00"), S("a", 0, "12:00", "16:00")]), [("short-rest", "a", 0, 1)],
   "touching shifts are short rest, not overlap")
eq(lambda: fc([S("a", 0, "06:00", "14:00"), S("a", 0, "22:00", "23:00")]), [], "gap of exactly 8 h is fine")
eq(lambda: fc([S("a", 0, "06:00", "14:00"), S("a", 0, "21:59", "23:00")]), [("short-rest", "a", 0, 1)],
   "gap of 7 h 59 is short")
eq(lambda: fc([S("a", 2, "08:00", "10:00"), S("a", 0, "08:00", "10:00"), S("a", 2, "09:00", "11:00")]),
   [("overlap", "a", 0, 2)], "indexes follow input order, not time order")
eq(lambda: fc([S("Ana", 0, "08:00", "16:00"), S("ana", 0, "08:00", "16:00")]), [], "worker names case-sensitive")
eq(lambda: fc([S("a", 0, "08:00", "08:00"), S("a", 1, "07:00", "09:00")]), [("overlap", "a", 0, 1)],
   "end == start is a 24-hour shift")
eq(lambda: fc(x for x in [S("a", 0, "08:00", "16:00"), S("a", 0, "10:00", "11:00")]), [("overlap", "a", 0, 1)],
   "generator input")
eq(lambda: fc([S("a", 0, "08:00", "12:00"), S("b", 0, "09:00", "10:00"), S("a", 0, "13:00", "14:00"),
               S("a", 0, "11:00", "15:00")]),
   [("short-rest", "a", 0, 2), ("overlap", "a", 0, 3), ("overlap", "a", 2, 3)], "three shifts, sorted pairs")
eq(lambda: fc([S("a", 0, "08:00", "09:00"), S("a", 0, "08:00", "09:00")]), [("overlap", "a", 0, 1)],
   "identical shifts listed once")


def _mutation():
    src = [S("a", 0, "08:00", "16:00"), S("a", 0, "10:00", "11:00")]
    before = list(src)
    fc(src)
    assert src == before


check("input not mutated", _mutation)


def _module_exists():
    import roster.conflicts  # noqa: F401


check("roster/conflicts.py exists", _module_exists)
for line in failed:
    print("FAIL", line)
print(f"{passed}/{passed + len(failed)} hidden checks passed")
sys.exit(1 if failed else 0)
