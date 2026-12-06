# stockroom

Workshop inventory on the command line: items, storage locations and every stock movement.
Python 3.11+, standard library only, works offline. No installation needed.

## Use

```powershell
python -m stockroom --store shop.json add BLT-0042 "M6 bolt" --unit pcs --reorder-level 20 --reorder-qty 50
python -m stockroom --store shop.json receive BLT-0042 120 A01 --ref PO-17
python -m stockroom --store shop.json issue BLT-0042 30 --ref job-5
python -m stockroom --store shop.json move BLT-0042 40 A01 B02
python -m stockroom --store shop.json count BLT-0042 B02 38
python -m stockroom --store shop.json list
python -m stockroom --store shop.json list --json
python -m stockroom --store shop.json low
python -m stockroom --store shop.json import-receipts receipts.csv
python -m stockroom --store shop.json history BLT-0042 --limit 5
```

`--store` defaults to `stockroom.json` in the current folder.

## Commands

| Command | Effect |
|---|---|
| `add SKU NAME --unit pcs\|m\|kg [--reorder-level Q] [--reorder-qty Q]` | register an item |
| `receive SKU QTY LOCATION [--ref TEXT]` | add stock |
| `issue SKU QTY [--from LOCATION] [--ref TEXT]` | remove stock, alphabetical locations first unless `--from` |
| `move SKU QTY FROM TO [--ref TEXT]` | move stock |
| `count SKU LOCATION QTY [--ref TEXT]` | stocktake; logs the signed change |
| `list [--json]` | items with totals |
| `low` | items at or below their reorder level, with the order quantity |
| `import-receipts FILE` | all-or-nothing CSV import (`sku,qty,location,ref`) |
| `history SKU [--limit N]` | movement log, newest first |

SKUs look like `BLT-0042`; locations like `A01`. `pcs` quantities are whole numbers; `m` and `kg` allow
two decimals and always print with two.

## Errors

Errors print one `error: ...` line on stderr and exit 1; usage errors exit 2. A failed command never
changes the store, and the store is replaced atomically.

## Check and build

```powershell
python -B scripts/check.py     # syntax and unit tests (ruff/pytest only if already installed)
python -B scripts/build.py     # dist/stockroom.pyz
python dist/stockroom.pyz --version
```
