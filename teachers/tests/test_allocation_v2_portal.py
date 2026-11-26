import json
from datetime import time, timedelta
from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory
from django.utils import timezone
from teachers.models import Teacher, Slot, Session, ExamDate
from teachers.allocation_v2_setup import create_draft
from teachers.allocation_v2_activation import activate_v2
from teachers.allocation_v2_runtime import book_v2
from teachers.allocation_v2_validation import AllocationValidationError, DutyLimits
from teachers.portal_api import portal_state
from teachers.views import dashboard_data

class PortalActivationTests(TestCase):
    def setUp(self):
        self.ts = {}
        for f,r,active in [('g','guest',True),('d','deputy_superintendent',True),('p','permanent',True),('old','guest',False)]:
            self.ts[f] = Teacher.objects.create(user=User.objects.create_user(username=f,is_active=active),faculty_id=f,full_name=f,role=r,final_duties=99)
        day=timezone.localdate()+timedelta(days=5)
        data=dict(name='portal',session_type='split',split_date=day+timedelta(days=1),room_capacity=50,buffer=0,
            booking_deadline=timezone.now()+timedelta(days=1),morning_start=time(9),morning_end=time(12),evening_start=time(15),evening_end=time(18),
            rules={1:{'guest':DutyLimits(1,1),'deputy_superintendent':DutyLimits(1,1)},2:{'permanent':DutyLimits(1,1),'guest':DutyLimits(1,1)}})
        self.s,_=create_draft(data,[dict(exam_name='Exam',exam_date=str(d),morning_students='50',evening_students='0') for d in (day,day+timedelta(days=1))],[])
        self.factory=RequestFactory()
    def state(self,f,view=portal_state):
        req=self.factory.get('/');req.user=self.ts[f].user
        return json.loads(view(req).content)
    def test_inactive_faculty_excluded(self):
        self.assertFalse(self.ts['old'].pool_allocations.exists())
    def test_draft_hidden_and_activates(self):
        self.assertIsNone(self.state('g')['session'])
        activate_v2(self.s.pk)
        self.assertEqual(self.state('g')['session']['status'],'active')
    def test_guest_first_and_second_pool(self):
        activate_v2(self.s.pk);d=self.state('g')
        self.assertEqual(d['quotas']['total'],2)
        self.assertEqual(d['session']['eligible_pools'],[1,2])
        self.assertEqual({s['phase'] for s in d['slots']},{'before','after'})
    def test_deputy_first_pool(self):
        activate_v2(self.s.pk);d=self.state('d')
        self.assertTrue(d['session']['can_book']);self.assertEqual(d['quotas']['total'],1)
        self.assertEqual([s['phase'] for s in d['slots']],['before'])
    def test_quota_stays_constant_after_booking(self):
        activate_v2(self.s.pk);slot=Slot.objects.order_by('exam_date__date').first()
        book_v2(self.s.pk,self.ts['g'].pk,slot.pk);d=self.state('g')
        self.assertEqual(d['quotas']['total'],2)
        self.assertFalse(d['slots'][0]['can_book']);self.assertTrue(d['slots'][1]['can_book'])
        self.assertEqual(self.state('g',dashboard_data)['final_duties'],0)
    def test_existing_active_blocks_activation(self):
        Session.objects.create(name='legacy',status='active')
        with self.assertRaises(AllocationValidationError):activate_v2(self.s.pk)
        self.s.refresh_from_db();self.assertEqual(self.s.status,'upcoming')
    def test_new_faculty_requires_new_draft(self):
        Teacher.objects.create(user=User.objects.create_user(username='new'),faculty_id='new',full_name='new',role='guest')
        with self.assertRaises(AllocationValidationError):activate_v2(self.s.pk)
    def test_expired_draft_rejected(self):
        ExamDate.objects.filter(session=self.s).update(booking_deadline=timezone.now()-timedelta(seconds=1))
        with self.assertRaises(AllocationValidationError):activate_v2(self.s.pk)
