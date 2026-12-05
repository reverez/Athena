"""Hidden checks for parcel-ledger. Never copied into the agent's workspace."""
import sys

from ledger import totals_by_destination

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


def raises_line(lines, n, note):
    def fn():
        try:
            totals_by_destination(lines)
        except ValueError as e:
            assert f"line {n}" in str(e), str(e)
            return
        raise AssertionError("no ValueError")
    check(note, fn)


eq(lambda: totals_by_destination([]), {}, "empty")
eq(lambda: totals_by_destination(["MAD; 3 OZ", "mad;1 Lb"]), {"MAD": 539}, "oz + lb, upper/mixed case units")
eq(lambda: totals_by_destination(["OSL; 0.4 g", "OSL; 0.4 g"]), {"OSL": 1}, "round once after summing")
eq(lambda: totals_by_destination(["LIS;1.5KG"]), {"LIS": 1500}, "no space between number and unit")
eq(lambda: totals_by_destination(["\tRIX ;\t2\tkg\t"]), {"RIX": 2000}, "tabs as whitespace")
eq(lambda: totals_by_destination(["  # skipped ; 1 kg", "OSL; 1 g"]), {"OSL": 1}, "indented comment")
gen = (x for x in ["OSL;1 kg", "LIS;1 kg", "osl;1 kg"])
eq(lambda: totals_by_destination(gen), {"OSL": 2000, "LIS": 1000}, "generator input")
src = ["OSL; 1 kg", "", "OSL; 1 kg"]
before = list(src)


def _mutation():
    try:
        totals_by_destination(src)
    except Exception:  # noqa: BLE001
        pass
    return src


eq(_mutation, before, "input not mutated")
raises_line(["OSL; 1 kg", "", "OSL 1 kg"], 3, "missing separator counts skipped lines")
raises_line(["# c", "OSL; kg"], 2, "missing number")
raises_line(["OSL; -1 kg"], 1, "negative weight")
raises_line(["OSL; 1 kg", "OSL; 2 stone"], 2, "unknown unit carries line number")
raises_line(["OSL; abc g"], 1, "non-numeric weight")
for line in failed:
    print("FAIL", line)
print(f"{passed}/{passed + len(failed)} hidden checks passed")
sys.exit(1 if failed else 0)
