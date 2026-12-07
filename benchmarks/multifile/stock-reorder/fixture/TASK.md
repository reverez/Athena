# Stock reorder plan

The `stock` package already loads a product catalog (`stock/catalog.py`) and computes average daily demand
(`stock/demand.py`). Both are correct. Add a new module `stock/reorder.py` with a function
`reorder_plan(catalog, on_hand, history, safety_days=2)` and export it from the package, so that
`from stock import reorder_plan` works. Do not change `test_stock.py` or this file.

## Inputs

- `catalog`: dict `{sku: Item}` as returned by `load_catalog`.
- `on_hand`: dict `{sku: units}`. Units may be negative (back-orders). A catalog sku missing from `on_hand`
  has 0 units.
- `history`: dict `{sku: [units sold per day, oldest first]}`. A catalog sku missing from `history` has no
  sales history.
- Keys of `on_hand` and `history` that are not in the catalog are ignored. Do not modify any input.

## Rules

For each catalog item that is **not discontinued**:

1. `demand = daily_demand(history[sku])` (use the existing function; it returns an exact `Fraction`).
2. `target` is the smallest integer greater than or equal to `demand * (lead_days + safety_days)`.
   Compute it exactly: floating-point error must not change the result.
3. `need = target - on_hand[sku]`. If `need <= 0`, the item is not ordered.
4. Otherwise the order quantity is `need` rounded **up** to a whole number of packs (a multiple of
   `pack_size`). A need that is already a multiple of the pack size is not rounded further.

## Result

A list of `(sku, quantity)` tuples, ordered by days of cover, lowest first, where days of cover is
`on_hand / demand` when demand is positive and infinite when demand is 0. Ties are ordered by sku.
