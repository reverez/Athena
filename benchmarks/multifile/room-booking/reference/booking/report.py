"""Day report."""


def day_report(ledger):
    rows = sorted(ledger.bookings.items(), key=lambda kv: (kv[1][0], kv[1][1].start, kv[0]))
    lines = []
    for booking_id, (room, span, people) in rows:
        noun = "person" if people == 1 else "people"
        lines.append(f"{room} {span} {people} {noun} (#{booking_id})")
    return "\n".join(lines)
