import unittest

from roster import parse_shift
from roster.conflicts import find_conflicts


class ConflictTest(unittest.TestCase):
    def test_overlap(self):
        shifts = [parse_shift("ana", 0, "08:00", "16:00"), parse_shift("ana", 0, "12:00", "20:00")]
        self.assertEqual(find_conflicts(shifts), [("overlap", "ana", 0, 1)])

    def test_short_rest(self):
        shifts = [parse_shift("ben", 0, "06:00", "14:00"), parse_shift("ben", 0, "18:00", "22:00")]
        self.assertEqual(find_conflicts(shifts), [("short-rest", "ben", 0, 1)])

    def test_overnight_overlaps_next_morning(self):
        shifts = [parse_shift("cy", 1, "05:00", "09:00"), parse_shift("cy", 0, "22:00", "06:00")]
        self.assertEqual(find_conflicts(shifts), [("overlap", "cy", 0, 1)])

    def test_separate_workers(self):
        shifts = [parse_shift("ana", 0, "08:00", "16:00"), parse_shift("ben", 0, "08:00", "16:00")]
        self.assertEqual(find_conflicts(shifts), [])
