# Meeting-room bookings

The `booking` package books meeting rooms for a single day. Its time-span API is changing and the package
has bugs. Make the package follow every rule below. Do not change `test_booking.py`, `booking/rooms.py`
or this file.

## Spans (`booking/times.py`) — API change

`parse_span(text)` no longer returns a tuple. It returns a `Span`, which must also be importable as
`from booking import Span`.

- `Span` is a frozen dataclass with two integer fields, `start` and `end`, in minutes since midnight. It is
  not a tuple: indexing and unpacking a `Span` are not supported, so every caller must use `.start` and
  `.end`.
- The text is `HH:MM-HH:MM`. Spaces around the whole text and around the `-` are ignored. Hours and minutes
  are exactly two digits each. Hours run from `00` to `23` and minutes from `00` to `59`. The one exception
  is that `24:00` is allowed as an end and means 1440.
- The end must be after the start.
- Any text that breaks these rules raises `ValueError` with exactly the message `bad span: ` followed by
  `repr()` of the original text, for example `bad span: '10:00-09:00'`.
- `str(span)` is `HH:MM-HH:MM` with two-digit hours and minutes, for example `09:05-10:00`.
- `span.overlaps(other)` is `True` when the two spans share at least one minute. Spans are half-open, so
  `09:00-10:00` and `10:00-11:00` do not overlap.

## Ledger (`booking/book.py`)

`Ledger(rooms)` takes `{room: capacity}`. `book(room, span, people)` accepts either a `Span` or its text
form and returns the new booking id. Ids are 1, 2, 3, … in booking order and are never reused. The checks
run in the order below, and each failure raises `BookingError` with exactly the message shown:

1. Unknown room: `unknown room: 'Cedar'` (the room's `repr()`).
2. The span text is parsed. Its `ValueError` propagates unchanged.
3. `people` must be an integer of at least 1, otherwise `bad people count: 0` (the value as given).
4. `people` may equal the capacity but must not exceed it: `over capacity: 7 > 6`.
5. The span must not overlap an existing booking for the same room: `overlaps booking 3`, giving the
   lowest such booking id.

`cancel(booking_id)` removes a booking, and its time becomes free again. Cancelling an id that is not
booked raises `BookingError` with the message `no booking 9`.

Neither method changes the `rooms` mapping given to `Ledger`.

## Report (`booking/report.py`)

`day_report(ledger)` returns one line per current booking, joined with `\n` and with no trailing newline.
Lines are sorted by room, then start time, then booking id. Each line is
`<room> <span> <N> people (#<id>)`, or `1 person` when N is 1. An empty ledger gives the empty string.
