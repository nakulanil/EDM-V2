from datetime import time, timedelta
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from teachers.models import Teacher, Slot, Booking, Session, Notification, ExamDate
from teachers.allocation_v2_setup import create_draft
from teachers.allocation_v2_validation import AllocationValidationError, DutyLimits
from teachers.allocation_v2_runtime import book_v2, cancel_v2, assign_v2

class RuntimeTests(TestCase):
    def setUp(self):
        self.ts={}
        for f,r in [('p','permanent'),('g','guest'),('d','deputy_superintendent'),('x','adhoc')]:
            self.ts[f]=Teacher.objects.create(user=User.objects.create_user(username=f),faculty_id=f,full_name=f,role=r,final_duties=99)
        now=timezone.now(); day=timezone.localdate()+timedelta(days=5)
        data=dict(name='runtime',session_type='non_split',split_date=None,room_capacity=50,buffer=0,
            booking_deadline=now+timedelta(days=1),morning_start=time(9),morning_end=time(12),evening_start=time(15),evening_end=time(18),
            rules={1:{'permanent':DutyLimits(2,2),'guest':DutyLimits(1,1),'deputy_superintendent':DutyLimits(1,1)}})
        self.s,_=create_draft(data,[dict(exam_name='Exam',exam_date=str(day),morning_students='50',evening_students='50')],[])
        self.m=Slot.objects.get(shift='Morning');self.e=Slot.objects.get(shift='Evening')
        self.s.status='active'; self.s.save(update_fields=['status'])
    def book(self,f,s): return book_v2(self.s.pk,self.ts[f].pk,s.pk)
    def test_guest_and_deputy_can_book(self):
        self.book('g',self.m);self.book('d',self.e)
        self.assertEqual(Booking.objects.count(),2)
        self.assertFalse(Teacher.objects.exclude(final_duties=99).exists())
    def test_excluded(self):
        with self.assertRaises(AllocationValidationError):self.book('x',self.m)
        self.assertFalse(Booking.objects.exists())
    def test_global_feasibility(self):
        self.book('g',self.m)
        with self.assertRaises(AllocationValidationError):self.book('d',self.m)
        self.m.refresh_from_db();self.assertEqual(self.m.filled_positions,1)
        self.assertEqual(Notification.objects.count(),1)
    def test_cancel(self):
        b=self.book('g',self.m);cancel_v2(self.s.pk,self.ts['g'].pk,b.pk)
        self.m.refresh_from_db();self.assertEqual(self.m.filled_positions,0)
        self.assertFalse(Booking.objects.exists());self.book('g',self.e)
    def test_assignment_idempotent(self):
        self.book('g',self.m)
        now=timezone.now()+timedelta(days=2)
        self.assertEqual(assign_v2(self.s.pk,now),3)
        self.assertEqual(assign_v2(self.s.pk,now),0)
        self.s.refresh_from_db();self.assertEqual(self.s.status,'completed')
        self.assertEqual(Booking.objects.count(),4)
        self.assertEqual(Booking.objects.filter(teacher=self.ts['p']).count(),2)
    def test_future_not_completed(self):
        self.assertEqual(assign_v2(self.s.pk),0)
        self.s.refresh_from_db();self.assertEqual(self.s.status,'active')
    def test_inactive_teacher_rejected(self):
        u=self.ts['g'].user;u.is_active=False;u.save(update_fields=['is_active'])
        with self.assertRaises(AllocationValidationError):self.book('p',self.m)
    def test_counter_corruption_rejected(self):
        Slot.objects.filter(pk=self.m.pk).update(filled_positions=1)
        with self.assertRaises(AllocationValidationError): self.book('p',self.e)
    def test_deadline(self):
        ExamDate.objects.update(booking_deadline=timezone.now()-timedelta(seconds=1))
        with self.assertRaises(AllocationValidationError):self.book('p',self.m)
