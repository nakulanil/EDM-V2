import unittest

from teachers.allocation_v2_validation import (
    AllocationValidationError, Capacity, DutyLimits, validate_final_allocation,
    validate_pool_capacity, validate_redistribution_capacity,
)


class AllocationV2ValidationTests(unittest.TestCase):
    def setUp(self):
        self.limits = {'permanent': DutyLimits(3, 8), 'guest': DutyLimits(1, 4)}
        self.teachers = {'A': 'permanent', 'B': 'permanent', 'C': 'guest'}

    def test_capacity(self):
        self.assertEqual(validate_pool_capacity(12, self.limits, self.teachers), Capacity(7, 20))

    def test_required_below_minimum(self):
        with self.assertRaises(AllocationValidationError):
            validate_pool_capacity(6, self.limits, self.teachers)

    def test_required_above_maximum(self):
        with self.assertRaises(AllocationValidationError):
            validate_pool_capacity(21, self.limits, self.teachers)

    def test_invalid_bounds(self):
        for bound in (DutyLimits(5, 4), DutyLimits(-1, 4), DutyLimits(0, -1), DutyLimits(1.5, 4)):
            with self.subTest(bound=bound), self.assertRaises(AllocationValidationError):
                validate_pool_capacity(3, {'guest': bound}, {'C': 'guest'})

    def test_empty_selection(self):
        with self.assertRaises(AllocationValidationError):
            validate_pool_capacity(0, {}, {})

    def test_no_teachers(self):
        with self.assertRaises(AllocationValidationError):
            validate_pool_capacity(0, self.limits, {})

    def test_excluded_teacher_in_eligible_map(self):
        with self.assertRaises(AllocationValidationError):
            validate_pool_capacity(12, self.limits, {**self.teachers, 'D': 'adhoc'})

    def test_redistribution_deficit_and_excess(self):
        self.assertEqual(validate_redistribution_capacity(12, self.limits, self.teachers, {'A': 3, 'B': 3, 'C': 1}), 5)
        self.assertEqual(validate_redistribution_capacity(12, self.limits, self.teachers, {'A': 8, 'B': 8, 'C': 4}), -8)

    def test_exact_final_total(self):
        validate_final_allocation(12, self.limits, self.teachers, {'A': 5, 'B': 5, 'C': 2, 'D': 0})

    def test_final_total_mismatch(self):
        for duties in ({'A': 3, 'B': 3, 'C': 1}, {'A': 8, 'B': 8, 'C': 4}):
            with self.subTest(duties=duties), self.assertRaises(AllocationValidationError):
                validate_final_allocation(12, self.limits, self.teachers, duties)

    def test_individual_bounds_even_if_sum_correct(self):
        for duties in ({'A': 2, 'B': 8, 'C': 2}, {'A': 9, 'B': 2, 'C': 1}):
            with self.subTest(duties=duties), self.assertRaises(AllocationValidationError):
                validate_final_allocation(12, self.limits, self.teachers, duties)

    def test_excluded_teacher_nonzero(self):
        with self.assertRaises(AllocationValidationError):
            validate_final_allocation(12, self.limits, self.teachers, {'A': 4, 'B': 4, 'C': 2, 'D': 2})

    def test_missing_teacher(self):
        with self.assertRaises(AllocationValidationError):
            validate_final_allocation(12, self.limits, self.teachers, {'A': 8, 'B': 4})

    def test_noninteger_or_negative_required(self):
        for value in (-1, 1.5, True):
            with self.subTest(value=value), self.assertRaises(AllocationValidationError):
                validate_pool_capacity(value, self.limits, self.teachers)


if __name__ == '__main__':
    unittest.main()
