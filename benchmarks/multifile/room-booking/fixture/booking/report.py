"""Day report."""


def day_report(ledger):
    lines = []
    for booking_id, (room, span, people) in ledger.bookings.items():
        lines.append(f"{room} {_fmt(span[0])}-{_fmt(span[1])} {people} people (#{booking_id})")
    return "\n".join(lines)


def _fmt(minutes):
    return f"{minutes // 60}:{minutes % 60}"
