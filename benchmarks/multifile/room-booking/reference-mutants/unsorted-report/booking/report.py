"""Day report."""


def day_report(ledger):
    rows = ledger.bookings.items()
    lines = []
    for booking_id, (room, span, people) in rows:
        noun = "person" if people == 1 else "people"
        lines.append(f"{room} {span} {people} {noun} (#{booking_id})")
    return "\n".join(lines)
