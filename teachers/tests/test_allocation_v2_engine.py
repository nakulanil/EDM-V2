import random
import unittest

from teachers.allocation_v2_engine import (
    PoolInput, plan_session, plan_pool, validate_shift_capacity,
)
from teachers.allocation_v2_validation import AllocationValidationError, DutyLimits

P, A, G, D = 'permanent', 'adhoc', 'guest', 'deputy_superintendent'


class EngineTests(unittest.TestCase):
    def test_balanced_without_credits(self):
        result = plan_session({1: PoolInput(11, {P: DutyLimits(2, 5)})}, dict.fromkeys('abc', P))[1]
        self.assertEqual(sorted(q.final_duties for q in result.quotas.values()), [3, 4, 4])

    def test_practical_relief(self):
        q = plan_session({1: PoolInput(10, {P: DutyLimits(0, 10)})}, {'a': P, 'b': P}, [('a', 12)])[1].quotas
        self.assertEqual((q['a'].final_duties, q['b'].final_duties), (3, 7))

    def test_floor_and_redistribution(self):
        result = plan_session({1: PoolInput(10, {P: DutyLimits(3, 8)})}, {'a': P, 'b': P}, [('a', 99)])[1]
        self.assertEqual([result.quotas[t].final_duties for t in 'ab'], [3, 7])
        self.assertLess(result.redistribution_difference, 0)

    def test_deficit_and_strict_ceiling(self):
        result = plan_session({1: PoolInput(15, {P: DutyLimits(0, 8)})}, {'a': P, 'b': P}, [('a', 12)])[1]
        self.assertEqual([result.quotas[t].final_duties for t in 'ab'], [7, 8])
        self.assertGreater(result.redistribution_difference, 0)

    def test_all_at_minimum(self):
        q = plan_session({1: PoolInput(6, {P: DutyLimits(3, 8)})}, {'a': P, 'b': P}, [('a', 90)])[1].quotas
        self.assertEqual([q[t].final_duties for t in 'ab'], [3, 3])

    def test_category_selection_and_bounds(self):
        q = plan_session({1: PoolInput(8, {G: DutyLimits(2, 3), D: DutyLimits(5, 6)})}, {'p': P, 'a': A, 'g': G, 'd': D})[1].quotas
        self.assertEqual(set(q), {'g', 'd'})
        self.assertEqual(sum(x.final_duties for x in q.values()), 8)

    def test_split_override(self):
        pools = {1: PoolInput(4, {P: DutyLimits(1, 4)}), 2: PoolInput(6, {P: DutyLimits(1, 4), G: DutyLimits(1, 4)})}
        plans = plan_session(pools, {'a': P, 'b': P, 'g': G}, [('a', 12), ('g', 6)], {'a': {1: 1, 2: 3}})
        self.assertEqual([plans[p].quotas['a'].practical_credits for p in (1, 2)], [1, 3])
        self.assertEqual(plans[2].quotas['g'].practical_credits, 2)
        self.assertNotIn('g', plans[1].quotas)

    def test_default_first_eligible_and_excluded(self):
        pools = {1: PoolInput(2, {P: DutyLimits(0, 3)}), 2: PoolInput(2, {G: DutyLimits(0, 3)})}
        plans = plan_session(pools, {'a': P, 'g': G, 'd': D}, [('a', 5), ('g', 6), ('d', 99)])
        self.assertEqual(plans[1].quotas['a'].practical_credits, 1)
        self.assertEqual(plans[2].quotas['g'].practical_credits, 2)
        self.assertNotIn('d', plans[2].quotas)

    def test_credit_floor_per_individual(self):
        q = plan_session({1: PoolInput(2, {P: DutyLimits(0, 3)})}, {'a': P, 'b': P}, [('a', 2), ('b', 2)])[1].quotas
        self.assertEqual(sum(x.practical_credits for x in q.values()), 0)

    def test_bad_inputs(self):
        pools = {1: PoolInput(2, {P: DutyLimits(0, 3)})}
        cases = [([('a', 3), ('a', 3)], None), ([('x', 3)], None), ([('a', -1)], None), ([('a', 1.5)], None), ([('a', 3)], {'a': {1: 2}}), ([], {'x': {1: 0}}), ([('a', 3)], {'a': {2: 1}})]
        for rows, overrides in cases:
            with self.subTest(rows=rows, overrides=overrides), self.assertRaises(AllocationValidationError):
                plan_session(pools, {'a': P}, rows, overrides)

    def test_bad_pool_configuration(self):
        for pools in ({}, {2: PoolInput(2, {P: DutyLimits(0, 3)})}, {1: PoolInput(0, {P: DutyLimits(0, 3)})}, {1: PoolInput(4, {P: DutyLimits(0, 3)})}, {1: PoolInput(1, {P: DutyLimits(2, 3)})}, {1: PoolInput(2, {P: DutyLimits(0, 3), G: DutyLimits(0, 3)})}, {1: PoolInput(2, {'unknown': DutyLimits(0, 3)})}):
            with self.subTest(pools=pools), self.assertRaises(AllocationValidationError):
                plan_session(pools, {'a': P})

    def test_shift_feasibility(self):
        plan = plan_session({1: PoolInput(4, {P: DutyLimits(0, 4)})}, {'a': P, 'b': P})[1]
        validate_shift_capacity(plan, [2, 2])
        for bad in ([3, 1], [2], [-1, 5]):
            with self.subTest(bad=bad), self.assertRaises(AllocationValidationError):
                validate_shift_capacity(plan, bad)

    def test_shift_feasibility_uneven_quota(self):
        plan = plan_session({1: PoolInput(4, {P: DutyLimits(0, 4)})}, {'a': P, 'b': P}, [('a', 12)])[1]
        with self.assertRaises(AllocationValidationError):
            validate_shift_capacity(plan, [2, 2])

    def test_deterministic(self):
        cfg = PoolInput(5, {P: DutyLimits(0, 4)})
        first = plan_pool(cfg, {'b': P, 'a': P}, {'a': 0, 'b': 0})
        second = plan_pool(cfg, {'a': P, 'b': P}, {'b': 0, 'a': 0})
        self.assertEqual(first, second)

    def test_random_feasible_cases(self):
        rng = random.Random(20261126)
        for i in range(2000):
            roster = {str(j): rng.choice([P, A, G, D]) for j in range(rng.randint(1, 30))}
            rules = {}
            for c in set(roster.values()):
                lo = rng.randint(0, 5)
                rules[c] = DutyLimits(lo, rng.randint(lo, 15))
            low = sum(rules[c].minimum for c in roster.values())
            high = sum(rules[c].maximum for c in roster.values())
            if not high:
                continue
            req = rng.randint(max(1, low), high)
            rows = [(t, rng.randint(0, 90)) for t in roster]
            plan = plan_session({1: PoolInput(req, rules)}, roster, rows)[1]
            self.assertEqual(sum(q.final_duties for q in plan.quotas.values()), req)
            for q in plan.quotas.values():
                for n in (q.initial, q.after_exemption, q.final_duties):
                    self.assertTrue(q.minimum <= n <= q.maximum)
