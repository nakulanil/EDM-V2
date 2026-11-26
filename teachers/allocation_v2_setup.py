"""Validate uploaded V2 session data, then persist an upcoming draft atomically."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from django.db import transaction
from django.utils import timezone
from .allocation_v2_engine import PoolInput, plan_session, validate_shift_capacity
from .allocation_v2_validation import AllocationValidationError, DutyLimits
from .models import (Teacher, Session, ExamDate, Exam, Slot, PracticalExamDuty,
                     SessionAllocationPolicy, AllocationPool, PoolCategoryRule, PoolTeacherAllocation)


def integer(value, label, minimum=0):
    try:
        if isinstance(value, bool):
            raise ValueError
        n = int(str(value).strip())
    except (TypeError, ValueError):
        raise AllocationValidationError(f'{label}: enter a whole number.') from None
    if not minimum <= n <= 2147483647:
        raise AllocationValidationError(f'{label}: must be between {minimum} and 2147483647.')
    return n


def nonblank(rows):
    return (r for r in rows if any(str(v or '').strip() for v in r.values()))


def parse_exam_rows(rows, capacity, buffer):
    exams = defaultdict(list)
    for row in nonblank(rows):
        name = row.get('exam_name', '').strip()
        if not name or len(name) > 255:
            raise AllocationValidationError('Exam name is required (maximum 255 characters).')
        try:
            day = date.fromisoformat(row.get('exam_date', ''))
        except ValueError:
            raise AllocationValidationError(f'{name}: invalid exam_date; use YYYY-MM-DD.') from None
        counts = [integer(row.get(k, '') or '0', f'{name}: {k}') for k in ('morning_students', 'evening_students')]
        if not any(counts):
            raise AllocationValidationError(f'{name}: at least one shift must have students.')
        exams[day].append((name, *counts))
    if not exams:
        raise AllocationValidationError('Exam file contains no exam rows.')
    shifts = {}
    for day, entries in exams.items():
        totals = [sum(r[i] for r in entries) for i in (1, 2)]
        integer(sum(totals), f'{day}: total students')
        shifts[day] = {s: integer(((n + capacity - 1)//capacity)*2 + buffer, f'{day}: {s} positions')
                       for s, n in zip(('Morning', 'Evening'), totals) if n}
    return dict(exams), shifts


def parse_practical_rows(rows):
    practical, overrides = [], {}
    for row in nonblank(rows):
        fid = row.get('faculty_id', '').strip()
        name = (row.get('teacher_name') or row.get('full_name') or '').strip()
        if not fid or not name or len(fid) > 50 or len(name) > 255:
            raise AllocationValidationError('Practical rows require valid faculty_id and teacher_name/full_name.')
        hours = integer(row.get('duty_hours', ''), f'{fid}: duty_hours')
        practical.append((fid, name, hours))
        values = [row.get(f'pool_{p}_credits', '') for p in (1, 2)]
        if any(v != '' for v in values):
            overrides[fid] = {p: integer(v, f'{fid}: pool {p} credits')
                              for p, v in enumerate(values, 1) if v != ''}
    return practical, overrides


@dataclass(frozen=True)
class SetupPlan:
    exams: dict
    shifts: dict
    practical: list
    pools: dict
    quotas: dict


def build_plan(data, exam_rows, practical_rows, roster):
    exams, shifts = parse_exam_rows(exam_rows, data['room_capacity'], data['buffer'])
    split = data['split_date']
    positions = (1, 2) if data['session_type'] == 'split' else (1,)
    if (len(positions) == 2) != bool(split):
        raise AllocationValidationError('A split date is required only for a split session.')
    groups = {p: [] for p in positions}
    for day, daily in shifts.items():
        p = 2 if split and day >= split else 1
        groups[p].extend(daily.values())
        first_shift = data['morning_start'] if 'Morning' in daily else data['evening_start']
        from datetime import datetime
        exam_start = timezone.make_aware(datetime.combine(day, first_shift))
        if data['booking_deadline'] >= exam_start:
            raise AllocationValidationError(f'Booking deadline must precede the first shift on {day}.')
    pools = {p: PoolInput(sum(groups[p]), data['rules'][p]) for p in positions}
    # Fast capacity checks before running the allocation heap.
    for p, cfg in pools.items():
        eligible = sum(c in cfg.limits for c in roster.values())
        if not groups[p]:
            raise AllocationValidationError(f'Pool {p} has no exam shifts.')
        if max(groups[p]) > eligible:
            raise AllocationValidationError(f'Pool {p}: a shift needs more invigilators than eligible teachers.')
        if any(b.minimum > len(groups[p]) for b in cfg.limits.values()):
            raise AllocationValidationError(f'Pool {p}: a category minimum exceeds the number of shifts.')
    practical, overrides = parse_practical_rows(practical_rows)
    quotas = plan_session(pools, roster, [(f, h) for f, _, h in practical], overrides)
    for p, plan in quotas.items():
        try:
            validate_shift_capacity(plan, groups[p])
        except AllocationValidationError as exc:
            raise AllocationValidationError(f'Pool {p}: {exc}') from exc
    return SetupPlan(exams, shifts, practical, pools, quotas)


@transaction.atomic
def create_draft(data, exam_rows, practical_rows):
    # Recalculate from the current roster under row locks, not a client preview.
    teachers = {t.faculty_id: t for t in Teacher.objects.filter(user__is_active=True).select_for_update().order_by('pk')}
    plan = build_plan(data, exam_rows, practical_rows, {f: t.role for f, t in teachers.items()})
    if data['booking_deadline'] <= timezone.now():
        raise AllocationValidationError('Booking deadline must be in the future.')
    session = Session.objects.create(name=data['name'], status='upcoming',
        room_capacity=data['room_capacity'])
    policy = SessionAllocationPolicy.objects.create(session=session,
        session_type=data['session_type'], split_date=data['split_date'])
    for p, cfg in plan.pools.items():
        pool = AllocationPool.objects.create(policy=policy, position=p)
        PoolCategoryRule.objects.bulk_create([PoolCategoryRule(pool=pool, category=c,
            minimum=b.minimum, maximum=b.maximum) for c, b in cfg.limits.items()])
        PoolTeacherAllocation.objects.bulk_create([PoolTeacherAllocation(pool=pool,
            teacher=teachers[f], category=q.category, minimum=q.minimum, maximum=q.maximum,
            practical_credits=q.practical_credits, final_duties=q.final_duties)
            for f, q in plan.quotas[p].quotas.items()])
    for day, rows in sorted(plan.exams.items()):
        ed = ExamDate.objects.create(session=session, date=day,
            total_students=sum(m+e for _,m,e in rows), booking_deadline=data['booking_deadline'],
            **{k:data[k] for k in ('morning_start','morning_end','evening_start','evening_end')})
        Exam.objects.bulk_create([Exam(exam_date=ed, exam_name=name, students=n, session=s)
            for name,m,e in rows for s,n in (('Morning',m),('Evening',e)) if n])
        Slot.objects.bulk_create([Slot(exam_date=ed, shift=s, total_positions=n)
                                 for s,n in plan.shifts[day].items()])
    PracticalExamDuty.objects.bulk_create([PracticalExamDuty(session=session, faculty_id=f,
        teacher_name=name, duty_hours=h) for f,name,h in plan.practical])
    return session, plan
