from .fines import fine_cents


def overdue_report(loans, today):
    totals, counts = {}, {}
    for loan in loans:
        fine = fine_cents(loan, today)
        if fine > 0:
            totals[loan.borrower] = totals.get(loan.borrower, 0) + fine
            counts[loan.borrower] = counts.get(loan.borrower, 0) + 1
    lines = []
    for who in sorted(totals, key=lambda b: (-totals[b], b)):
        n, cents = counts[who], totals[who]
        lines.append(f"{who}: {n} item{'' if n == 1 else 's'}, ${cents // 100}.{cents % 100:02d}")
    return lines
