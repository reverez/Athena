# Parcel ledger

`ledger/` turns a manifest of parcel lines into total weight per destination.

Manifest format, one parcel per line: `DEST;WEIGHT UNIT`, for example `OSL; 1.5 kg`.

Required behaviour:

1. Whitespace around fields and between the number and the unit is ignored. Destination codes are
   compared case-insensitively and reported in upper case.
2. Units are case-insensitive: `g`, `kg`, `lb` (453.59237 g) and `oz` (28.349523125 g).
   Any other unit raises `ValueError`.
3. Blank lines and lines whose first non-space character is `#` are skipped.
4. A malformed line (no `;`, missing or non-numeric weight, negative weight, unknown unit) raises
   `ValueError` whose message contains `line N`, where N is the 1-based line number in the manifest
   (counting skipped lines).
5. `totals_by_destination(lines)` returns a dict mapping destination to total grams, rounded to the
   nearest integer **once per destination after summing** (not per parcel). Input lines may be any
   iterable of strings, including a generator, and must not be modified.

Run the tests with `python -B -m unittest -v` from this folder. Do not edit the tests.
