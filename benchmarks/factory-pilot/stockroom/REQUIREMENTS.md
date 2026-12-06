# stockroom: workshop inventory (requirements v1)

A small workshop needs a command-line inventory program. It tracks parts, where they are stored and every
stock movement. It must run offline on native Windows (and elsewhere) with Python 3.11 or later and the
standard library only. Deliver a complete, maintainable product: source, automated tests, user
documentation and a single-file runnable build.

## Running the program

`python -m stockroom [--store PATH] COMMAND [ARGS]`

- `--store PATH` selects the JSON data file. The default is `stockroom.json` in the current directory.
  A store that does not exist yet means an empty inventory. It is created on the first successful change.
- `--version` prints `stockroom 0.1.0`.
- Exit codes: `0` on success, `1` for an error the program detects, and `2` for a command-line usage
  error (unknown command, missing argument, invalid choice).
- An error prints exactly one line to standard error, starting with `error: `, and prints nothing to
  standard output. **A command that fails changes nothing**: the store file stays byte-for-byte the same.
- A store that cannot be read or parsed gives `error: cannot read store PATH`, with PATH as given.
- Writes are atomic. Write a temporary file in the same folder, then replace the store, so an
  interrupted write never leaves a partial store.

## Values

- **SKU**: three capital letters, a hyphen and four digits, for example `BLT-0042`. Anything else gives
  `error: invalid SKU 'VALUE'`.
- **Location**: one capital letter and two digits, for example `A01`. Anything else gives
  `error: invalid location 'VALUE'`.
- **Unit**: `pcs`, `m` or `kg`.
- **Quantity**: a positive amount written as digits with an optional decimal point and at most two decimal
  places, for example `3`, `1.5` or `0.25`. For `pcs` it must be a whole number written without a decimal
  point. Zero, negative values, exponents, more than two decimals and fractional `pcs` give
  `error: invalid quantity 'VALUE'`.
  Use exact decimal arithmetic, never binary floating point.
- **Display**: `pcs` quantities print as whole numbers (`12`). `m` and `kg` quantities always print with
  exactly two decimals (`1.50`, `3.00`). Every output, including JSON, uses this format.
- **Name**: 1–60 characters after trimming surrounding spaces. Otherwise `error: invalid name`.
- An unknown SKU gives `error: unknown SKU SKU`.

## Commands

### `add SKU NAME --unit UNIT [--reorder-level Q] [--reorder-qty Q]`
Registers an item with no stock and prints `added SKU`. The reorder level defaults to zero (zero is
allowed here). The reorder quantity defaults to one unit. Both follow the quantity rules for the item's
unit. A duplicate SKU gives `error: SKU already exists`.

### `receive SKU QTY LOCATION [--ref TEXT]`
Adds stock at a location and prints `received QTY UNIT of SKU at LOCATION`, with QTY in display format.

### `issue SKU QTY [--from LOCATION] [--ref TEXT]`
Removes stock and prints `issued QTY UNIT of SKU`.
- With `--from`, stock comes only from that location. If the location has too little, the command gives
  `error: insufficient stock of SKU at LOCATION (have HAVE, need QTY)`.
- Without `--from`, stock comes from locations in alphabetical order, each emptied before the next is
  used. If the total is too small, the command gives `error: insufficient stock of SKU (have TOTAL, need QTY)`.
- A location whose quantity reaches zero is removed.

### `move SKU QTY FROM TO [--ref TEXT]`
Moves stock between locations and prints `moved QTY UNIT of SKU from FROM to TO`. The same location
twice gives `error: source and destination are the same`. Too little stock at FROM gives the same
insufficient-stock error as `issue --from`.

### `count SKU LOCATION QTY [--ref TEXT]`
Stocktake: sets the quantity at a location to QTY (`0` is allowed and removes the location), then prints
`counted SKU at LOCATION: QTY UNIT`.

### `list [--json]`
One line per item, sorted by SKU: `SKU TOTAL UNIT NAME`, separated by single spaces. An item with no
stock shows a total of zero in display format. With `--json`, prints a JSON array, sorted by SKU, of
`{"sku", "name", "unit", "total", "locations"}`. `locations` maps each location to its quantity, and
every quantity is a string in display format.

### `low`
Reorder report. An item is low when its reorder level is above zero and its total stock is **at or below**
that level. For each low item, sorted by SKU, print `SKU TOTAL ORDER UNIT`. ORDER is the smallest
multiple of the reorder quantity that brings the total **above** the reorder level. When no item is low,
print `no items below reorder level`.

### `import-receipts FILE`
Imports a UTF-8 CSV with the header `sku,qty,location,ref`. `ref` may be empty, and blank lines are
ignored. Every row is validated before anything is imported. The first invalid row gives
`error: line N: REASON`. N counts file lines from 1, with the header as line 1. REASON is the text the
matching single command would print after `error: `, for example `invalid quantity '0'`. When any row
fails, nothing is imported. On success the command prints `imported N receipts`.

### `history SKU [--limit N]`
Prints the item's movement log, newest first: `SEQ ACTION QTY LOCATION REF`. Show `-` when there is no
reference. SEQ is one sequence number across the whole store, starting at 1. ACTION is one of `receive`,
`issue`, `move-out`, `move-in` or `count`.
- An issue that draws from several locations records one entry per location.
- A move records `move-out` and then `move-in`.
- A count records the signed change, for example `+2`, `-1.50` or `+0` for pcs. The other actions record
  positive quantities.
- `--limit N` (N ≥ 1) shows only the newest N entries.

## Deliverables

1. Source in the `stockroom` package, split into cohesive modules. Do not put the whole program in one file.
2. An automated `unittest` suite covering the rules above, run by `python -B scripts/check.py`.
3. `README.md` documenting installation-free use, every command with an example, error behaviour and
   how to build.
4. `python -B scripts/build.py` builds `dist/stockroom.pyz` with the standard library `zipapp` module.
   `python dist/stockroom.pyz ...` must behave exactly like `python -m stockroom ...`.
5. No third-party dependencies, no network access, and no files written outside the store, `dist/` and
   temporary files.
