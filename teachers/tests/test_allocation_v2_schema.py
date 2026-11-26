from datetime import date
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase
from teachers.models import (Session, Teacher, SessionAllocationPolicy, AllocationPool,
                             PoolCategoryRule, PoolTeacherAllocation)


class AllocationSchemaTests(TestCase):
    def setUp(self):
        self.session = Session.objects.create(name='V2 test')
        self.policy = SessionAllocationPolicy.objects.create(session=self.session, session_type='split', split_date=date(2027, 1, 1))
        self.pool = AllocationPool.objects.create(policy=self.policy, position=1)
        self.teacher = Teacher.objects.create(user=User.objects.create_user('test'), faculty_id='T1', full_name='Test teacher', role='guest')

    def test_legacy_session_untouched(self):
        legacy = Session.objects.create(name='Legacy', semester_type='even', minimum_duty=4)
        self.assertFalse(SessionAllocationPolicy.objects.filter(session=legacy).exists())
        self.assertEqual(legacy.minimum_duty, 4)

    def test_independent_category_rules(self):
        second = AllocationPool.objects.create(policy=self.policy, position=2)
        PoolCategoryRule.objects.create(pool=self.pool, category='guest', minimum=2, maximum=4)
        PoolCategoryRule.objects.create(pool=second, category='guest', minimum=1, maximum=6)
        PoolCategoryRule.objects.create(pool=second, category='deputy_superintendent', minimum=0, maximum=2)
        self.assertEqual(second.category_rules.count(), 2)

    def test_split_date_required(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            SessionAllocationPolicy.objects.create(session=Session.objects.create(name='Bad'), session_type='split')

    def test_non_split_date_forbidden(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            SessionAllocationPolicy.objects.create(session=Session.objects.create(name='Bad'), session_type='non_split', split_date=date(2027, 1, 1))

    def test_invalid_position(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            AllocationPool.objects.create(policy=self.policy, position=3)

    def test_duplicate_pool(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            AllocationPool.objects.create(policy=self.policy, position=1)

    def test_duplicate_category(self):
        PoolCategoryRule.objects.create(pool=self.pool, category='guest', minimum=1, maximum=2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PoolCategoryRule.objects.create(pool=self.pool, category='guest', minimum=2, maximum=4)

    def test_invalid_category_bounds(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            PoolCategoryRule.objects.create(pool=self.pool, category='guest', minimum=5, maximum=4)

    def test_invalid_category(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            PoolCategoryRule.objects.create(pool=self.pool, category='invented', minimum=0, maximum=5)

    def allocation(self, final):
        return PoolTeacherAllocation.objects.create(pool=self.pool, teacher=self.teacher, category='guest', minimum=2, maximum=5, practical_credits=4, final_duties=final)

    def test_quota_bounds(self):
        for final in (1, 6):
            with self.subTest(final=final), self.assertRaises(IntegrityError), transaction.atomic():
                self.allocation(final)
        self.assertEqual(self.allocation(2).final_duties, 2)

    def test_duplicate_teacher(self):
        self.allocation(3)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.allocation(4)

    def test_session_delete_cascades_policy(self):
        self.allocation(3)
        self.session.delete()
        self.assertFalse(PoolTeacherAllocation.objects.exists())
        self.assertTrue(Teacher.objects.filter(pk=self.teacher.pk).exists())
