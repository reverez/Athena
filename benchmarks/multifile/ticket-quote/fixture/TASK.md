# Ticket quotes

`tickets/` handles museum ticket orders. Fix order parsing and add price quotes.

Existing code (keep its behaviour):
- `tickets.catalog.PRICES` maps ticket types to prices in cents: adult 1200, child 600, senior 800.

Required:

1. `tickets.order.parse_order(text)` reads one entry per line in the form `<count> <type>` and returns a
   dict mapping type to count, in the order each type first appears.
2. `#` starts a comment that runs to the end of the line. Blank lines (and lines that are only a comment)
   are ignored. Surrounding whitespace is ignored and the type is case-insensitive (`2 Adult` is `adult`).
   A type that appears on several lines has its counts added together.
3. Errors raise `ValueError` with these exact messages, where `N` is the 1-based line number in the text
   (blank and comment lines count):
   - a line that is not exactly two words: `line N: bad line`
   - a count that is not a positive whole number written with digits only: `line N: bad count`
   - an unknown type: `line N: unknown ticket type <type>` with the type in lower case.
4. Create a new module `tickets/pricing.py` with `quote(order, day)` returning the total in whole cents
   for an order dict like the one `parse_order` returns. `day` is one of `mon tue wed thu fri sat sun`
   exactly (lower case); anything else raises `ValueError` with message `bad day: <day>`.
5. Family deal: every 2 adults together with 2 children cost 3000 cents instead of their normal price.
   Apply it as many times as the order allows; the remaining tickets pay normal prices.
6. On `tue`, senior tickets cost 455 cents.
7. Group discount: an order of 10 or more tickets in total gets 10% off the price after family deals. The
   discount is rounded down to whole cents.
8. An order of more than 20 tickets raises `ValueError` with message `too many tickets`. An empty order
   costs 0.
9. Export it from the package so that `from tickets import quote` works.

Run the tests with `python -B -m unittest -v` from this folder. Do not edit the tests.
