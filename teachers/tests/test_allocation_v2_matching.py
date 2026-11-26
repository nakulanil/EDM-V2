from collections import Counter
from itertools import combinations, product
import unittest
from teachers.allocation_v2_matching import match_remaining
from teachers.allocation_v2_validation import AllocationValidationError

class MatchingTests(unittest.TestCase):
    def test_exact(self):
        q={'a':2,'b':1,'c':1}; c={1:2,2:2}
        pairs=match_remaining(q,c)
        self.assertEqual(Counter(t for t,s in pairs),q)
        self.assertEqual(Counter(s for t,s in pairs),c)
        self.assertEqual(len(set(pairs)),4)

    def test_locally_valid_booking_breaks_global_schedule(self):
        q={'a':2,'b':1}; c={1:2,2:1}
        self.assertEqual(len(match_remaining(q,c)),3)
        with self.assertRaises(AllocationValidationError): match_remaining(q,c,[('b',2)])

    def test_existing_bookings(self):
        pairs=match_remaining({'a':2,'b':1},{1:2,2:1},[('b',1)])
        self.assertEqual(set(pairs),{('a',1),('a',2)})

    def test_invalid_fixed(self):
        for fixed in [[('a',1),('a',1)],[('z',1)],[('a',2)]]:
            with self.assertRaises(AllocationValidationError): match_remaining({'a':1},{1:1},fixed)

    def test_bad_totals(self):
        with self.assertRaises(AllocationValidationError): match_remaining({'a':2},{1:1})

    def test_exhaustive_small(self):
        # Compare every 3x3 degree sequence against enumerated valid schedules.
        edges=list(product(range(3),repeat=2))
        feasible=set()
        for mask in range(512):
            pairs=[e for i,e in enumerate(edges) if mask & (1<<i)]
            feasible.add((tuple(sum(t==i for t,s in pairs) for i in range(3)),tuple(sum(s==i for t,s in pairs) for i in range(3))))
        for q,c in product(product(range(4),repeat=3),repeat=2):
            if (q,c) in feasible:
                pairs=match_remaining(dict(enumerate(q)),dict(enumerate(c)))
                self.assertEqual(tuple(sum(t==i for t,s in pairs) for i in range(3)),q)
                self.assertEqual(tuple(sum(s==i for t,s in pairs) for i in range(3)),c)
            else:
                with self.assertRaises(AllocationValidationError): match_remaining(dict(enumerate(q)),dict(enumerate(c)))
