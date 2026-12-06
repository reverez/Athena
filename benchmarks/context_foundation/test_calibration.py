import unittest

from calibration import calibrate
from fixture import digest


def serialize(prompt):
    return "TEST_TEMPLATE\n" + prompt


def fake_count(text):
    # Test double only; line count is NOT a token count.
    return len(text.splitlines()) * 10


class CalibrationTests(unittest.TestCase):
    def test_reaches_mock_target_and_pins_serialization(self):
        result = calibrate(seed=12, case="early", target=2050, serialize=serialize,
                           count_tokens=fake_count, initial_records=100)
        self.assertEqual(result.status, "planned_within_tolerance")
        self.assertLessEqual(abs(result.planned_tokens - 2050), 20)
        self.assertEqual(result.serialized_input_sha256, digest(serialize(result.fixture.prompt)))
        self.assertIsNone(result.fixture.manifest["token_count"])

    def test_unreachable_target_is_not_pass(self):
        result = calibrate(seed=12, case="early", target=999999,
                           serialize=serialize, count_tokens=fake_count,
                           initial_records=30, max_records=34, max_trials=4)
        self.assertEqual(result.status, "planned_outside_tolerance")
        self.assertLessEqual(len(result.trials), 4)

    def test_nonmonotone_counter_remains_bounded(self):
        result = calibrate(seed=12, case="early", target=1000, serialize=serialize,
                           count_tokens=lambda text: 333 if len(text) % 2 else 2222,
                           initial_records=40, max_records=55, max_trials=5)
        self.assertEqual(result.status, "planned_outside_tolerance")
        self.assertLessEqual(len(result.trials), 5)
        self.assertEqual(len(dict(result.trials)), len(result.trials))

    def test_invalid_adapter_output_refused(self):
        for bad in (None, True, 0, 10.0):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                calibrate(seed=12, case="early", target=1000, serialize=serialize,
                          count_tokens=lambda text: bad)

    def test_invalid_limits_refused(self):
        with self.assertRaises(ValueError):
            calibrate(seed=12, case="early", target=1000, serialize=serialize,
                      count_tokens=fake_count, max_trials=33)


if __name__ == "__main__":
    unittest.main()
