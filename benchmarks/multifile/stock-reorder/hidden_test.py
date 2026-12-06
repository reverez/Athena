"""Hidden checks for stock-reorder. Never copied into the agent's workspace."""
import copy
import sys

from stock import load_catalog

passed, failed = 0, []


def check(note, fn):
    global passed
    try:
        fn()
        passed += 1
    except Exception as e:  # noqa: BLE001 - every check is independent
        failed.append(f"{note}: {e!r}")


def plan(rows, on_hand, history, **kw):
    from stock import reorder_plan
    return reorder_plan(load_catalog(rows), on_hand, history, **kw)


def eq(get, want, note):
    def fn():
        got = get()
        assert got == want, (got, want)
    check(note, fn)


def item(sku, pack=1, lead=3, **kw):
    return {"sku": sku, "pack_size": pack, "lead_days": lead, **kw}


eq(lambda: plan([item("A", pack=4)], {"A": 4}, {"A": [2] * 7}), [("A", 8)], "need 6 rounds up to 2 packs of 4")
eq(lambda: plan([item("A", pack=4)], {"A": 2}, {"A": [2] * 7}), [("A", 8)], "need 8 with pack 4 is not rounded further")
eq(lambda: plan([item("A")], {"A": 0}, {"A": [1, 2]}), [("A", 8)], "target is the ceiling of 1.5 x 5 = 7.5")
eq(lambda: plan([item("A", lead=5)], {"A": 0}, {"A": [4, 4, 4, 4, 4, 4, 5]}), [("A", 29)],
   "exact arithmetic: 29/7 x 7 days is 29, not 30")
eq(lambda: plan([item("A", discontinued=True), item("B")], {"A": 0, "B": 0}, {"A": [5] * 7, "B": [1] * 7}),
   [("B", 5)], "discontinued items are never ordered")
eq(lambda: plan([item("A")], {}, {"A": [1] * 7}), [("A", 5)], "missing on-hand counts as 0")
eq(lambda: plan([item("A")], {"A": 0}, {}), [], "no history and no stock: nothing to order")
eq(lambda: plan([item("A", pack=2)], {"A": -3}, {}), [("A", 4)], "a back-order with no demand is covered in packs")
eq(lambda: plan([item("C"), item("B"), item("A")], {"A": 3, "B": 2, "C": 2}, {"A": [3] * 7, "B": [1] * 7, "C": [1] * 7}),
   [("A", 12), ("B", 3), ("C", 3)], "ordered by days of cover, ties by sku")
eq(lambda: plan([item("A", pack=2), item("Z")], {"A": -1, "Z": 0}, {"Z": [1] * 7}),
   [("Z", 5), ("A", 2)], "zero demand has infinite cover and sorts last")
eq(lambda: plan([item("A")], {"A": 3}, {"A": [1] * 7}, safety_days=0), [], "safety_days is honoured")
eq(lambda: plan([item("A")], {"A": 0}, {"A": [100, 100, 100, 1, 1, 1, 1, 1, 1, 1]}), [("A", 5)],
   "only the last 7 days of history count")
eq(lambda: plan([item("A")], {"A": 0, "X": -9}, {"A": [1] * 7, "X": [9] * 7}), [("A", 5)],
   "skus outside the catalog are ignored")


def _not_mutated():
    on_hand, history = {"A": 1}, {"A": [2, 2, 2]}
    before = copy.deepcopy((on_hand, history))
    plan([item("A", pack=3)], on_hand, history)
    assert (on_hand, history) == before


check("inputs not mutated", _not_mutated)


def _module_exists():
    import stock.reorder  # noqa: F401


check("stock/reorder.py exists", _module_exists)
for line in failed:
    print("FAIL", line)
print(f"{passed}/{passed + len(failed)} hidden checks passed")
sys.exit(1 if failed else 0)
