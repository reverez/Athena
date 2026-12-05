RATE = {"book": 25, "dvd": 100}
GRACE = {"book": 2, "dvd": 0}
CAP_CENTS = 2000


def fine_cents(loan, today):
    """Fine in cents for one loan as of `today` (a date)."""
    if loan.kind not in RATE:
        raise ValueError(f"unknown item kind: {loan.kind}")
    end = loan.returned or today
    late = (end - loan.due).days
    if late <= GRACE[loan.kind]:
        return 0
    return min(late * RATE[loan.kind], CAP_CENTS)
