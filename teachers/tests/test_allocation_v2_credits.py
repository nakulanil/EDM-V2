import unittest
from teachers.allocation_v2_credits import partition_practical_credits as partition
from teachers.allocation_v2_validation import AllocationValidationError


class PracticalCreditTests(unittest.TestCase):
    def test_default_first(self):
        self.assertEqual(partition(12, [2, 1]), {1: 4, 2: 0})

    def test_default_second_only(self):
        self.assertEqual(partition(12, [2]), {2: 4})

    def test_default_non_split(self):
        self.assertEqual(partition(8, [1]), {1: 2})

    def test_excluded(self):
        self.assertEqual(partition(30, []), {})

    def test_override(self):
        self.assertEqual(partition(12, [1, 2], {1: 1, 2: 3}), {1: 1, 2: 3})
        self.assertEqual(partition(12, [1, 2], {2: 4}), {1: 0, 2: 4})

    def test_double_count(self):
        with self.assertRaises(AllocationValidationError):
            partition(12, [1, 2], {1: 4, 2: 4})

    def test_incomplete_override(self):
        with self.assertRaises(AllocationValidationError):
            partition(12, [1, 2], {1: 1, 2: 2})

    def test_wrong_pool(self):
        with self.assertRaises(AllocationValidationError):
            partition(12, [1], {2: 4})

    def test_invalid_hours(self):
        for hours in (-1, 1.5, True):
            with self.subTest(hours=hours), self.assertRaises(AllocationValidationError):
                partition(hours, [1])

    def test_invalid_credits(self):
        for credits in (-1, 1.5, True):
            with self.subTest(credits=credits), self.assertRaises(AllocationValidationError):
                partition(12, [1], {1: credits})

    def test_invalid_pools(self):
        for pools in ([1, 1], [3], [True]):
            with self.subTest(pools=pools), self.assertRaises(AllocationValidationError):
                partition(12, pools)
