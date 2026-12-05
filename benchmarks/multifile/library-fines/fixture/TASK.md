# Library fines

`loans/` tracks borrowed items. Fix the fine calculation and add an overdue report.

Existing code (keep its behaviour):
- `loans.dates.parse_date("YYYY-MM-DD")` returns a `datetime.date`.
- `loans.model.make_loan(item, borrower, kind, due, returned=None)` returns a
  `Loan(item, borrower, kind, due, returned)` with `due` and `returned` as dates (`returned` is `None`
  while the item is still out).

Required:

1. `loans.fines.fine_cents(loan, today)` returns the fine in whole cents. The days late are the calendar
   days from `due` to the return date, or to `today` if the item has not been returned. An item returned
   (or, if still out, checked) on or before its due date has no fine.
2. Rates: a `"book"` costs 25 cents per late day; a `"dvd"` costs 100 cents per late day.
3. Books have a grace period: a book that is 1 or 2 days late has no fine. From 3 days late, every late
   day is charged, including the first two (3 days late is 75 cents). DVDs have no grace period.
4. The fine for one loan never exceeds 2000 cents.
5. Any other kind raises `ValueError` whose message is exactly `unknown item kind: <kind>`
   (for example `unknown item kind: cd`).
6. Create a new module `loans/report.py` with `overdue_report(loans, today)`. `loans` is any iterable of
   `Loan` (a generator is allowed). It returns a list of strings, one per borrower whose total fine is
   greater than zero, in the form `"<borrower>: <n> item(s), $<dollars>.<cents>"`, where `<n>` counts that
   borrower's loans with a fine greater than zero, the word is `item` when `<n>` is 1 and `items`
   otherwise, and the amount always has two cent digits (`$0.75`, `$20.00`).
7. Order the lines by total fine, largest first; borrowers with equal totals are ordered by name
   (plain, case-sensitive string order).
8. Export it from the package so that `from loans import overdue_report` works.

Run the tests with `python -B -m unittest -v` from this folder. Do not edit the tests.
