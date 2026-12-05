RATE = {"book": 25, "dvd": 100}
GRACE_DAYS = 2


def fine_cents(loan, today):
    """Fine in cents for one loan as of `today` (a date)."""
    end = loan.returned or today
    late = (end - loan.due).days - GRACE_DAYS
    if late <= 0:
        return 0
    return late * RATE[loan.kind]
