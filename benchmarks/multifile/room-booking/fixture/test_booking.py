import unittest

from booking import BookingError, Ledger, day_report, load_rooms, parse_span


class BookingTest(unittest.TestCase):
    def test_span_fields(self):
        span = parse_span("09:00-10:30")
        self.assertEqual((span.start, span.end), (540, 630))

    def test_book_and_report(self):
        ledger = Ledger(load_rooms("Atlas,6\nBirch,4"))
        self.assertEqual(ledger.book("Atlas", "09:00-10:30", 3), 1)
        self.assertEqual(day_report(ledger), "Atlas 09:00-10:30 3 people (#1)")

    def test_overlap_rejected(self):
        ledger = Ledger({"Atlas": 6})
        ledger.book("Atlas", "09:00-10:00", 2)
        with self.assertRaises(BookingError):
            ledger.book("Atlas", "09:30-11:00", 2)

    def test_unknown_room(self):
        with self.assertRaises(BookingError):
            Ledger({"Atlas": 6}).book("Cedar", "09:00-10:00", 2)


if __name__ == "__main__":
    unittest.main()
