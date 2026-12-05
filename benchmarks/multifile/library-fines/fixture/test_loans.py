import unittest
from datetime import date

from loans import make_loan
from loans.fines import fine_cents
from loans.report import overdue_report


class FineTest(unittest.TestCase):
    def test_book_five_days_late(self):
        loan = make_loan("b1", "ana", "book", "2026-03-01", "2026-03-06")
        self.assertEqual(fine_cents(loan, date(2026, 3, 10)), 125)

    def test_returned_early(self):
        loan = make_loan("b1", "ana", "book", "2026-03-01", "2026-02-27")
        self.assertEqual(fine_cents(loan, date(2026, 3, 10)), 0)


class ReportTest(unittest.TestCase):
    def test_one_borrower(self):
        loans = [make_loan("b1", "ana", "book", "2026-03-01", "2026-03-06"),
                 make_loan("b2", "ana", "book", "2026-03-01", "2026-03-05")]
        self.assertEqual(overdue_report(loans, date(2026, 3, 10)), ["ana: 2 items, $2.25"])
