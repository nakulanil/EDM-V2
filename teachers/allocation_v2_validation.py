"""Pure validation primitives for configurable, single-pool duty allocation.

No database writes, scheduling or practical-credit policy are performed here.
The caller supplies the selected category limits and eligible teachers for one pool.
"""
from dataclasses import dataclass
from typing import Mapping


class AllocationValidationError(ValueError):
    """The pool cannot be allocated under its configuration."""


@dataclass(frozen=True)
class DutyLimits:
    minimum: int
    maximum: int


@dataclass(frozen=True)
class Capacity:
    minimum: int
    maximum: int


def _nonnegative_integer(value: int, label: str) -> None:
    if type(value) is not int or value < 0:
        raise AllocationValidationError(f"{label} must be a non-negative integer.")


def validate_pool_capacity(
    required: int,
    limits: Mapping[str, DutyLimits],
    eligible_teachers: Mapping[str, str],
) -> Capacity:
    """Check aggregate duty-count feasibility, not actual slot schedulability."""
    _nonnegative_integer(required, "Required duties")
    if not limits:
        raise AllocationValidationError("Select at least one teacher category.")
    for category, bound in limits.items():
        _nonnegative_integer(bound.minimum, f"{category}: minimum")
        _nonnegative_integer(bound.maximum, f"{category}: maximum")
        if bound.minimum > bound.maximum:
            raise AllocationValidationError(f"{category}: minimum exceeds maximum.")
    counts = dict.fromkeys(limits, 0)
    for teacher, category in eligible_teachers.items():
        if category not in limits:
            raise AllocationValidationError(f"Teacher {teacher}: category is not selected.")
        counts[category] += 1
    if not eligible_teachers:
        raise AllocationValidationError("No eligible teachers in the pool.")
    lower = sum(counts[c] * b.minimum for c, b in limits.items())
    upper = sum(counts[c] * b.maximum for c, b in limits.items())
    if required < lower:
        raise AllocationValidationError(
            f"Required duties ({required}) are below combined minimum ({lower})."
        )
    if required > upper:
        raise AllocationValidationError(
            f"Required duties ({required}) exceed combined maximum ({upper})."
        )
    return Capacity(lower, upper)


def _validate_individual_bounds(
    limits: Mapping[str, DutyLimits],
    eligible_teachers: Mapping[str, str],
    assignments: Mapping[str, int],
) -> None:
    for teacher, duties in assignments.items():
        _nonnegative_integer(duties, f"Teacher {teacher}: duties")
        if teacher not in eligible_teachers and duties != 0:
            raise AllocationValidationError(f"Excluded teacher {teacher} has nonzero duties.")
    for teacher, category in eligible_teachers.items():
        if teacher not in assignments:
            raise AllocationValidationError(f"Missing allocation for teacher {teacher}.")
        duties = assignments[teacher]
        bound = limits[category]
        if not bound.minimum <= duties <= bound.maximum:
            raise AllocationValidationError(
                f"Teacher {teacher}: {duties} outside [{bound.minimum}, {bound.maximum}]."
            )


def validate_redistribution_capacity(
    required: int,
    limits: Mapping[str, DutyLimits],
    eligible_teachers: Mapping[str, str],
    assignments: Mapping[str, int],
) -> int:
    """Check bounded provisional counts; return signed deficit (negative = excess)."""
    capacity = validate_pool_capacity(required, limits, eligible_teachers)
    _validate_individual_bounds(limits, eligible_teachers, assignments)
    total = sum(assignments.values())
    difference = required - total
    if difference > capacity.maximum - total:
        raise AllocationValidationError("Insufficient remaining duty capacity.")
    if -difference > total - capacity.minimum:
        raise AllocationValidationError("Insufficient capacity to remove excess duties.")
    return difference


def validate_final_allocation(
    required: int,
    limits: Mapping[str, DutyLimits],
    eligible_teachers: Mapping[str, str],
    assignments: Mapping[str, int],
) -> None:
    difference = validate_redistribution_capacity(required, limits, eligible_teachers, assignments)
    if difference:
        raise AllocationValidationError(
            f"Allocation total does not equal required duties (difference: {difference})."
        )
