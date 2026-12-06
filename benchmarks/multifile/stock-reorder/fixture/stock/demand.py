"""Average daily demand."""
from fractions import Fraction


def daily_demand(history, window=7):
    """Exact mean of the last `window` days of sales (all days if fewer); 0 for no history."""
    recent = list(history)[-window:]
    if not recent:
        return Fraction(0)
    return Fraction(sum(recent), len(recent))
