"""The booking ledger."""
from .times import parse_span


class BookingError(Exception):
    pass


class Ledger:
    def __init__(self, rooms):
        self.rooms = dict(rooms)
        self.bookings = {}      # id -> (room, span, people)
        self._by_room = {}      # room -> list of spans
        self._next = 1

    def book(self, room, span_text, people):
        if room not in self.rooms:
            raise BookingError(f"unknown room {room}")
        span = parse_span(span_text)
        if people >= self.rooms[room]:
            raise BookingError("over capacity")
        for other in self._by_room.get(room, []):
            if span[0] <= other[1] and other[0] <= span[1]:
                raise BookingError("overlap")
        booking_id = self._next
        self._next += 1
        self.bookings[booking_id] = (room, span, people)
        self._by_room.setdefault(room, []).append(span)
        return booking_id

    def cancel(self, booking_id):
        del self.bookings[booking_id]
