"""Room catalogue."""


def load_rooms(text):
    """'name,capacity' lines -> {name: capacity}. Blank lines and '#' comments are ignored."""
    rooms = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 2 or not parts[0] or not parts[1].isdigit() or int(parts[1]) < 1:
            raise ValueError(f"line {number}: bad room")
        rooms[parts[0]] = int(parts[1])
    return rooms
