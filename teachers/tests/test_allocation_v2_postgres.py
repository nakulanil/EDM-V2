"""V2 regression tests against real PostgreSQL and authenticated HTTP views."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import time, timedelta
from threading import Barrier
from time import perf_counter
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection, connections, close_old_connections
from django.test import Client, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from teachers.models import Booking, ExamDate, PoolTeacherAllocation, Session, Slot, Teacher
from teachers.allocation_v2_setup import create_draft
from teachers.allocation_v2_activation import activate_v2
from teachers.allocation_v2_validation import DutyLimits
from teachers.tests.test_college_excel_import import excel_file


class V2PostgresRegression(TransactionTestCase):
    def setUp(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Requires PostgreSQL row locking')

    def roster(self, n):
        teachers = []
        for i in range(n):
            role = ('permanent', 'adhoc', 'guest', 'deputy_superintendent')[i % 4]
            u = User.objects.create_user(username=f'v2-load-{i}', password='test-only')
            teachers.append(Teacher.objects.create(user=u, faculty_id=f'V2-{i:03d}',
                full_name=f'Synthetic Teacher {i}', role=role, final_duties=99))
        return teachers

    def draft(self, n):
        teachers = self.roster(n)
        day = timezone.localdate() + timedelta(days=5)
        data = dict(name='V2 regression', session_type='non_split', split_date=None,
            room_capacity=50, buffer=0, booking_deadline=timezone.now()+timedelta(days=1),
            morning_start=time(9), morning_end=time(12), evening_start=time(15), evening_end=time(18),
            rules={1: {r: DutyLimits(1, 1) for r in {t.role for t in teachers}}})
        # n/2 invigilators in each shift, two per room; n must be divisible by four.
        students = str(n // 4 * 50)
        s, _ = create_draft(data, [dict(exam_name='Synthetic Exam', exam_date=str(day),
            morning_students=students, evening_students=students)], [])
        activate_v2(s.pk)
        slots = {x.shift:x for x in Slot.objects.filter(exam_date__session=s)}
        return s, teachers, slots

    def parallel(self, tasks, workers=12, synchronize=False):
        gate = Barrier(len(tasks)) if synchronize else None
        def request(task):
            user_id, url = task
            close_old_connections()
            try:
                client = Client()
                client.force_login(User.objects.get(pk=user_id))
                if gate:
                    gate.wait(timeout=30)
                response = client.post(url)
                self.assertIn(response.status_code, (200, 409), response.content[:500])
                self.assertEqual(response.json()['ok'], response.status_code == 200)
                return response.status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(request, t) for t in tasks]
            return [f.result() for f in as_completed(futures, timeout=180)]

    def finish_and_check(self, s, teachers, slots):
        ExamDate.objects.filter(session=s).update(booking_deadline=timezone.now()-timedelta(seconds=1))
        call_command('run_scheduler', once=True)
        s.refresh_from_db()
        self.assertEqual(s.status, 'completed')
        bookings = Booking.objects.filter(slot__exam_date__session=s)
        self.assertEqual(bookings.count(), len(teachers))
        counts = Counter(bookings.values_list('teacher_id', flat=True))
        self.assertEqual(counts, Counter({t.pk:1 for t in teachers}))
        for slot in slots.values():
            slot.refresh_from_db()
            self.assertEqual(slot.filled_positions, slot.total_positions)
            self.assertEqual(bookings.filter(slot=slot).count(), slot.total_positions)
        self.assertFalse(Teacher.objects.exclude(final_duties=99).exists())
        self.assertFalse(PoolTeacherAllocation.objects.filter(pool__policy__session=s).exclude(final_duties=1).exists())
        call_command('run_scheduler', once=True)
        self.assertEqual(bookings.count(), len(teachers))
        client = Client()
        client.force_login(teachers[0].user)
        report = client.get(reverse('portal_report_api'))
        self.assertEqual(report.status_code, 200)
        self.assertIn(b'Total Duties   : 1', report.content)
        pdf = client.get(reverse('download_my_report'))
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b'%PDF-'))

    def test_hundred_faculty_http_contention_then_scheduler(self):
        s, teachers, slots = self.draft(100)
        url = reverse('portal_book_api', args=[slots['Morning'].pk])
        start = perf_counter()
        results = self.parallel([(t.user_id, url) for t in teachers])
        print(f'V2 100-faculty HTTP burst (12 workers): {perf_counter()-start:.2f}s', flush=True)
        self.assertEqual(Counter(results), {200:50, 409:50})
        self.assertEqual(Booking.objects.filter(slot=slots['Morning']).count(), 50)
        self.assertEqual(Booking.objects.count(), 50)
        self.finish_and_check(s, teachers, slots)
        self.assertEqual(Booking.objects.filter(auto_assigned=True).count(), 50)

    def test_concurrent_same_teacher_and_double_cancellation(self):
        s, teachers, slots = self.draft(4)
        t = teachers[0]
        urls = [reverse('portal_book_api', args=[slot.pk]) for slot in slots.values()]
        results = self.parallel([(t.user_id, u) for u in urls], workers=2, synchronize=True)
        self.assertEqual(Counter(results), {200:1, 409:1})
        booking = Booking.objects.get(teacher=t)
        cancel = reverse('portal_cancel_api', args=[booking.pk])
        results = self.parallel([(t.user_id, cancel)]*2, workers=2, synchronize=True)
        self.assertEqual(Counter(results), {200:1, 409:1})
        self.assertFalse(Booking.objects.exists())
        self.assertFalse(Slot.objects.exclude(filled_positions=0).exists())
        self.finish_and_check(s, teachers, slots)

    def test_admin_excel_preview_invalid_save_valid_save_activation(self):
        self.roster(4)
        admin = User.objects.create_superuser(username='v2-admin', password='test-only')
        self.client.force_login(admin)
        url = reverse('admin:session_v2_create')
        self.assertEqual(self.client.get(url).status_code, 200)
        day = timezone.localdate() + timedelta(days=5)
        def form(action, maximum):
            d = dict(name='V2 admin integration', session_type='non_split', room_capacity='50', buffer='0',
                booking_deadline=timezone.localtime(timezone.now()+timedelta(days=1)).strftime('%Y-%m-%dT%H:%M'),
                morning_start='09:00', morning_end='12:00', evening_start='15:00', evening_end='18:00',
                action=action, excel_file=excel_file('exams.xlsx',
                ['exam_name','exam_date','morning_students','evening_students'], [['Synthetic', str(day), 50, 50]]))
            for role in ('permanent','adhoc','guest','deputy_superintendent'):
                d.update({f'p1_{role}':'on',f'p1_{role}_minimum':'0',f'p1_{role}_maximum':str(maximum)})
            return d
        response = self.client.post(url, form('preview', 1))
        self.assertContains(response, 'Pool 1 — 4 required duties')
        self.assertFalse(Session.objects.exists())
        response = self.client.post(url, form('save', 0))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Session.objects.exists())
        self.assertFalse(Slot.objects.exists())
        response = self.client.post(url, form('save', 1))
        self.assertEqual(response.status_code, 200)
        s = Session.objects.get()
        self.assertEqual(s.status, 'upcoming')
        self.assertEqual(PoolTeacherAllocation.objects.filter(pool__policy__session=s).count(),4)
        response = self.client.post(reverse('admin:teachers_session_changelist'), {
            'action':'activate_v2_draft','_selected_action':[str(s.pk)],'index':'0'})
        self.assertEqual(response.status_code, 302)
        s.refresh_from_db()
        self.assertEqual(s.status,'active')
