from datetime import date, time, timedelta, datetime
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from unittest.mock import patch
from teachers.allocation_v2_setup import create_draft, build_plan
from teachers.allocation_v2_validation import AllocationValidationError, DutyLimits
from teachers.models import (Teacher, Session, ExamDate, Slot, Exam, PracticalExamDuty,
    PoolTeacherAllocation, SessionAllocationPolicy)


class SetupTests(TestCase):
    def setUp(self):
        for f, role in [('p1','permanent'),('p2','permanent'),('g1','guest'),('g2','guest')]:
            Teacher.objects.create(user=User.objects.create_user(username=f), faculty_id=f,
                full_name=f, role=role, final_duties=99)
        self.day=timezone.localdate()+timedelta(days=5)
        self.data=dict(name='V2 Test', session_type='non_split', split_date=None,
            room_capacity=50,buffer=0,booking_deadline=timezone.now()+timedelta(days=1),
            morning_start=time(9),morning_end=time(12),evening_start=time(15),evening_end=time(18),
            rules={1:{'permanent':DutyLimits(1,2)}})
        self.rows=[dict(exam_name='Maths',exam_date=str(self.day),morning_students='50',evening_students='50')]
        self.practical=[]

    def preview(self):
        return build_plan(self.data,self.rows,self.practical,dict(Teacher.objects.values_list('faculty_id','role')))

    def test_preview_never_writes(self):
        plan=self.preview()
        self.assertEqual(plan.quotas[1].required,4)
        self.assertFalse(Session.objects.exists())

    def test_create_exact_draft(self):
        s,p=create_draft(self.data,self.rows,self.practical)
        self.assertEqual(s.status,'upcoming')
        self.assertEqual(s.allocation_policy.session_type,'non_split')
        self.assertEqual(Slot.objects.count(),2)
        self.assertEqual(Exam.objects.count(),2)
        self.assertEqual(list(PoolTeacherAllocation.objects.values_list('final_duties',flat=True)),[2,2])
        self.assertFalse(Teacher.objects.exclude(final_duties=99).exists())

    def test_infeasible_never_writes(self):
        self.data['rules'][1]['permanent']=DutyLimits(0,1)
        with self.assertRaises(AllocationValidationError):
            create_draft(self.data,self.rows,self.practical)
        self.assertFalse(Session.objects.exists())
        self.assertFalse(ExamDate.objects.exists())
        self.assertFalse(SessionAllocationPolicy.objects.exists())

    def test_negative_students(self):
        self.rows[0]['morning_students']='-5'
        with self.assertRaises(AllocationValidationError): self.preview()

    def test_invalid_practical_and_duplicate(self):
        row=dict(faculty_id='p1',teacher_name='p1',duty_hours='3')
        for rows in ([row,row],[dict(row,duty_hours='-1')],[dict(row,faculty_id='unknown')]):
            self.practical=rows
            with self.assertRaises(AllocationValidationError): self.preview()

    def test_split_and_credits(self):
        day2=self.day+timedelta(days=30)
        self.data.update(session_type='split',split_date=day2)
        self.data['rules'][2]={'permanent':DutyLimits(1,2),'guest':DutyLimits(0,2)}
        self.rows.append(dict(self.rows[0],exam_date=str(day2)))
        self.practical=[dict(faculty_id='p1',teacher_name='p1',duty_hours='6',pool_1_credits='1',pool_2_credits='1')]
        s,p=create_draft(self.data,self.rows,self.practical)
        self.assertEqual([p.quotas[k].quotas['p1'].practical_credits for k in (1,2)],[1,1])
        self.assertEqual(PracticalExamDuty.objects.count(),1)
        self.assertEqual(s.allocation_policy.pools.count(),2)

    def test_empty_split_pool(self):
        self.data.update(session_type='split',split_date=self.day+timedelta(days=30))
        self.data['rules'][2]=self.data['rules'][1]
        with self.assertRaises(AllocationValidationError): self.preview()

    def test_deadline_after_exam(self):
        self.data['booking_deadline']=timezone.now()+timedelta(days=10)
        with self.assertRaises(AllocationValidationError): self.preview()

    def test_rollback_after_write(self):
        with patch('teachers.allocation_v2_setup.Slot.objects.bulk_create',side_effect=RuntimeError('injected')):
            with self.assertRaises(RuntimeError): create_draft(self.data,self.rows,self.practical)
        self.assertFalse(Session.objects.exists())
        self.assertFalse(PoolTeacherAllocation.objects.exists())
        self.assertFalse(ExamDate.objects.exists())

    def test_shift_overcapacity(self):
        self.rows[0]['morning_students']='100'
        with self.assertRaises(AllocationValidationError): self.preview()
