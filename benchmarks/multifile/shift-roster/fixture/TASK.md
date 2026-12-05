# Shift roster conflicts

`roster/` models work shifts. Add conflict detection.

Existing code (keep its behaviour):
- `roster.timeutil.to_minutes("HH:MM")` returns minutes after midnight.
- `roster.model.parse_shift(worker, day, start, end)` returns a `Shift(worker, day, start, end)` whose
  `start` and `end` are absolute minutes counted from day 0 at 00:00. An `end` at or before `start`
  means the shift finishes on the next day (so `end == start` is a 24-hour shift).

Required:

1. Create a new module `roster/conflicts.py` with a function `find_conflicts(shifts)`.
2. `shifts` is any iterable of `Shift` (a generator is allowed) and must not be modified.
3. Compare every pair of shifts belonging to the same worker. Worker names are compared exactly
   (case-sensitive).
4. A pair is an `"overlap"` when the two half-open intervals `[start, end)` intersect. Two shifts that
   only touch (one ends exactly when the other starts) do not overlap.
5. A pair that does not overlap is a `"short-rest"` when the gap between the end of the earlier shift
   and the start of the later one is less than 8 hours (480 minutes). A gap of exactly 480 minutes is fine.
6. Return a list of tuples `(kind, worker, i, j)` where `i < j` are the positions of the two shifts in
   the input order (0-based), sorted by `(i, j)`. Each pair appears at most once.
7. Export it from the package so that `from roster import find_conflicts` works.

Run the tests with `python -B -m unittest -v` from this folder. Do not edit the tests.
