"""Pure, deterministic V2 quota planning. No persistence or booking side effects."""
from dataclasses import dataclass
from heapq import heapify, heappop, heappush
from typing import Mapping

from .allocation_v2_credits import partition_practical_credits
from .allocation_v2_validation import (
    AllocationValidationError, DutyLimits, validate_pool_capacity,
    validate_redistribution_capacity, validate_final_allocation,
)

CATEGORIES = frozenset(('permanent', 'adhoc', 'guest', 'deputy_superintendent'))


@dataclass(frozen=True)
class PoolInput:
    required: int
    limits: Mapping[str, DutyLimits]


@dataclass(frozen=True)
class TeacherQuota:
    category: str
    minimum: int
    maximum: int
    initial: int
    practical_credits: int
    after_exemption: int
    final_duties: int


@dataclass(frozen=True)
class PoolPlan:
    required: int
    quotas: Mapping[str, TeacherQuota]
    redistribution_difference: int


def _nonnegative(value, label):
    if type(value) is not int or value < 0:
        raise AllocationValidationError(f'{label} must be a non-negative integer.')


def _balance(counts, bounds, credits, difference):
    """Add to lowest or remove from highest combined workload, within bounds."""
    if not difference:
        return
    adding = difference > 0
    direction = 1 if adding else -1
    def available(t):
        return counts[t] < bounds[t].maximum if adding else counts[t] > bounds[t].minimum
    def key(t):
        # Tie preference preserves practical relief when combined workloads tie.
        return (direction * (counts[t] + credits[t]), direction * credits[t], t)
    heap = [key(t) for t in counts if available(t)]
    heapify(heap)
    for _ in range(abs(difference)):
        if not heap:
            raise AllocationValidationError('Redistribution exhausted permitted duty capacity.')
        _, _, teacher = heappop(heap)
        counts[teacher] += direction
        if available(teacher):
            heappush(heap, key(teacher))


def plan_pool(config, eligible, credits):
    """All three allocation stages respect final theory limits.

    Initial gross workload target follows V1's theory + practical idea, using
    individually earned credits (not floor of combined hours), capped at the
    aggregate configured maximum. Redistribution uses theory + practical credits
    as its workload measure. Credits need not produce a full theory reduction
    when strict limits or total duty demand prevent that.
    """
    if any(c not in CATEGORIES for c in config.limits):
        raise AllocationValidationError('Unknown category in pool rules.')
    if set(config.limits) - set(eligible.values()):
        raise AllocationValidationError('A selected category has no eligible teachers.')
    capacity = validate_pool_capacity(config.required, config.limits, eligible)
    if set(credits) != set(eligible):
        raise AllocationValidationError('Practical credit keys must match eligible teachers.')
    for t, c in credits.items():
        _nonnegative(c, f'{t}: credits')
    bounds = {t: config.limits[c] for t, c in eligible.items()}
    initial = {t: b.minimum for t, b in bounds.items()}
    initial_target = min(capacity.maximum, config.required + sum(credits.values()))
    _balance(initial, bounds, dict.fromkeys(eligible, 0), initial_target - sum(initial.values()))
    validate_redistribution_capacity(config.required, config.limits, eligible, initial)
    provisional = {t: max(bounds[t].minimum, min(bounds[t].maximum, n - credits[t]))
                   for t, n in initial.items()}
    difference = validate_redistribution_capacity(config.required, config.limits, eligible, provisional)
    final = provisional.copy()
    _balance(final, bounds, credits, difference)
    validate_final_allocation(config.required, config.limits, eligible, final)
    return PoolPlan(config.required, {
        t: TeacherQuota(eligible[t], bounds[t].minimum, bounds[t].maximum,
                        initial[t], credits[t], provisional[t], final[t])
        for t in sorted(eligible)
    }, difference)


def plan_session(pools, teacher_categories, practical_rows=(), credit_overrides=None):
    """Plan one/two pools from faculty-ID keyed data.

    practical_rows is an iterable of (faculty_id, integer_hours). Repeated IDs
    are rejected, not silently added or overwritten; supply one consolidated
    row per teacher. Overrides map faculty ID to {pool_position: credits}.
    """
    if any(type(p) is not int for p in pools) or set(pools) not in ({1}, {1, 2}):
        raise AllocationValidationError('Session must have pool 1, or pools 1 and 2.')
    for t, c in teacher_categories.items():
        if not isinstance(t, str) or not t.strip() or c not in CATEGORIES:
            raise AllocationValidationError('Invalid faculty ID or category in teacher roster.')
    hours = {}
    for t, value in practical_rows:
        if t not in teacher_categories:
            raise AllocationValidationError(f'Unknown faculty ID in practical records: {t}.')
        if t in hours:
            raise AllocationValidationError(f'Duplicate practical record for {t}; consolidate the hours first.')
        _nonnegative(value, f'{t}: practical hours')
        hours[t] = value
    overrides = {} if credit_overrides is None else credit_overrides
    if set(overrides) - set(teacher_categories):
        raise AllocationValidationError('Practical credit override references unknown faculty ID.')
    eligible = {p: {t: c for t, c in teacher_categories.items() if c in cfg.limits}
                for p, cfg in pools.items()}
    # Validate every pool before calculating any assignments.
    for p, cfg in pools.items():
        try:
            if cfg.required == 0:
                raise AllocationValidationError('Pool must contain at least one required duty.')
            if set(cfg.limits) - CATEGORIES:
                raise AllocationValidationError('Unknown category in pool rules.')
            if set(cfg.limits) - set(eligible[p].values()):
                raise AllocationValidationError('A selected category has no eligible teachers.')
            validate_pool_capacity(cfg.required, cfg.limits, eligible[p])
        except AllocationValidationError as exc:
            raise AllocationValidationError(f'Pool {p}: {exc}') from exc
    credits = {p: {} for p in pools}
    for t in teacher_categories:
        positions = [p for p in pools if t in eligible[p]]
        try:
            partition = partition_practical_credits(hours.get(t, 0), positions, overrides.get(t))
        except AllocationValidationError as exc:
            raise AllocationValidationError(f'Teacher {t}: {exc}') from exc
        for p, c in partition.items():
            credits[p][t] = c
    return {p: plan_pool(pools[p], eligible[p], credits[p]) for p in sorted(pools)}


def validate_shift_capacity(plan, shift_positions):
    """Exact quota feasibility for unrestricted teacher-to-shift eligibility.

    Each teacher can take at most one duty per shift. Caller must supply at most
    two distinct shifts per exam date, with no other teacher-specific restrictions.
    Does not account for already booked slots, department constraints or availability.
    Uses bipartite degree-sequence feasibility (prefix inequalities).
    """
    positions = list(shift_positions)
    for n in positions:
        _nonnegative(n, 'Shift positions')
    if sum(positions) != plan.required:
        raise AllocationValidationError('Shift positions do not match planned duty total.')
    quotas = sorted((q.final_duties for q in plan.quotas.values()), reverse=True)
    prefix = 0
    for k, n in enumerate(quotas, 1):
        prefix += n
        if prefix > sum(min(k, s) for s in positions):
            raise AllocationValidationError('Teacher quotas cannot fit the available shifts.')
