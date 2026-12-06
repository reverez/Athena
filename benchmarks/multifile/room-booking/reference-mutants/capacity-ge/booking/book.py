"""The booking ledger."""
from .times import Span, parse_span


class BookingError(Exception):
    pass


class Ledger:
    def __init__(self, rooms):
        self.rooms = dict(rooms)
        self.bookings = {}      # id -> (room, span, people)
        self._by_room = {}      # room -> {id: span}
        self._next = 1

    def book(self, room, span, people):
        if room not in self.rooms:
            raise BookingError(f"unknown room: {room!r}")
        if not isinstance(span, Span):
            span = parse_span(span)
        if not isinstance(people, int) or isinstance(people, bool) or people < 1:
            raise BookingError(f"bad people count: {people}")
        if people >= self.rooms[room]:
            raise BookingError(f"over capacity: {people} > {self.rooms[room]}")
        taken = self._by_room.get(room, {})
        clashes = sorted(i for i, other in taken.items() if span.overlaps(other))
        if clashes:
            raise BookingError(f"overlaps booking {clashes[0]}")
        booking_id = self._next
        self._next += 1
        self.bookings[booking_id] = (room, span, people)
        self._by_room.setdefault(room, {})[booking_id] = span
        return booking_id

    def cancel(self, booking_id):
        if booking_id not in self.bookings:
            raise BookingError(f"no booking {booking_id}")
        room, _span, _people = self.bookings.pop(booking_id)
        del self._by_room[room][booking_id]
