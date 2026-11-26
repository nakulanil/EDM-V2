"""Pure credit partitioning; no DB writes. Each teacher's credits are computed once."""
from .allocation_v2_validation import AllocationValidationError


def partition_practical_credits(hours, eligible_pools, overrides=None):
    """Return pool -> credits. Default: all credits to first eligible pool.

    An explicit override must distribute all earned credits across eligible pools.
    An entirely excluded teacher receives no credits in either pool.
    Credit allocation is not necessarily effective relaxation after minimum limits.
    """
    if type(hours) is not int or hours < 0:
        raise AllocationValidationError('Practical hours must be a non-negative integer.')
    pools = tuple(eligible_pools)
    if any(type(p) is not int or p not in (1, 2) for p in pools) or len(set(pools)) != len(pools):
        raise AllocationValidationError('Eligible pool positions must be unique and equal to 1 or 2.')
    result = dict.fromkeys(sorted(pools), 0)
    if overrides is None:
        if result:
            result[min(result)] = hours // 3
        return result
    for pool, credits in overrides.items():
        if type(pool) is not int or pool not in result:
            raise AllocationValidationError('Practical credits cannot be assigned to an ineligible pool.')
        if type(credits) is not int or credits < 0:
            raise AllocationValidationError('Practical credits must be non-negative integers.')
        result[pool] = credits
    expected = hours // 3 if result else 0
    if sum(result.values()) != expected:
        raise AllocationValidationError(f'Practical credits must total {expected}; received {sum(result.values())}.')
    return result
