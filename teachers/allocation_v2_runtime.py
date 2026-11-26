"""Session-scoped V2 booking and assignment. No mutable legacy quota counters.

All V2 writes use the session row as the first lock, and are atomic. The
activation UI is intentionally separate; do not activate V2 drafts manually.
"""
from collections import Counter
from django.db import transaction
from django.utils import timezone
from .models import Session, SessionAllocationPolicy, PoolTeacherAllocation, Slot, Booking, Notification
from .allocation_v2_validation import AllocationValidationError
from .allocation_v2_matching import match_remaining


def is_v2(session_id):
    return SessionAllocationPolicy.objects.filter(session_id=session_id).exists()


def position(policy, day):
    return 2 if policy.session_type == 'split' and day >= policy.split_date else 1


def load_state(session):
    policy = session.allocation_policy
    expected = {1, 2} if policy.session_type == 'split' else {1}
    pools = {p.position: p for p in policy.pools.all()}
    if set(pools) != expected:
        raise AllocationValidationError('Session pool configuration is invalid.')
    slots = list(Slot.objects.filter(exam_date__session=session).select_related('exam_date').order_by('exam_date__date','shift','pk'))
    seen = set()
    for s in slots:
        key = (s.exam_date.date, s.shift)
        if s.shift not in ('Morning','Evening') or key in seen:
            raise AllocationValidationError('Duplicate or invalid exam shift.')
        seen.add(key)
    by_id = {s.pk:s for s in slots}
    targets = {p: {} for p in expected}
    for a in PoolTeacherAllocation.objects.filter(pool__policy=policy).select_related('teacher__user', 'pool'):
        if not a.teacher.user.is_active or a.teacher.role != a.category:
            raise AllocationValidationError('Faculty roster changed after allocation; administrator review required.')
        targets[a.pool.position][a.teacher_id] = a.final_duties
    fixed = {p: [] for p in expected}
    counts = Counter()
    for b in Booking.objects.filter(slot__exam_date__session=session):
        s = by_id[b.slot_id]
        fixed[position(policy, s.exam_date.date)].append((b.teacher_id, b.slot_id))
        counts[b.slot_id] += 1
    if any(s.filled_positions != counts[s.pk] for s in slots):
        raise AllocationValidationError('Slot counters do not match recorded bookings; administrator review required.')
    capacities = {p: {} for p in expected}
    for s in slots:
        capacities[position(policy, s.exam_date.date)][s.pk] = s.total_positions
    if any(not capacities[p] for p in expected):
        raise AllocationValidationError('A session pool has no slots.')
    return policy, by_id, targets, capacities, fixed


def _solve(targets, capacities, fixed):
    return {p:match_remaining(targets[p], capacities[p], fixed[p]) for p in targets}


@transaction.atomic
def book_v2(session_id, teacher_id, slot_id):
    session = Session.objects.select_for_update().get(pk=session_id)
    if session.status != 'active':
        raise AllocationValidationError('This exam session is not active.')
    policy, slots, targets, capacities, fixed = load_state(session)
    s = slots.get(slot_id)
    if s is None or timezone.now() >= s.exam_date.booking_deadline:
        raise AllocationValidationError('Slot not available or booking deadline has passed.')
    p = position(policy, s.exam_date.date)
    if targets[p].get(teacher_id, 0) <= 0:
        raise AllocationValidationError('You have no duty allocation in this pool.')
    if (teacher_id, slot_id) in fixed[p]:
        raise AllocationValidationError('You already booked this slot.')
    fixed[p].append((teacher_id, slot_id))
    _solve(targets, capacities, fixed)
    booking = Booking.objects.create(teacher_id=teacher_id, slot=s)
    s.filled_positions += 1
    s.save(update_fields=['filled_positions'])
    Notification.objects.create(teacher_id=teacher_id, activity='booked', message=f'You booked {s.shift} on {s.exam_date.date}.')
    return booking


@transaction.atomic
def cancel_v2(session_id, teacher_id, booking_id):
    session = Session.objects.select_for_update().get(pk=session_id)
    if session.status != 'active':
        raise AllocationValidationError('This exam session is not active.')
    b = Booking.objects.filter(pk=booking_id, teacher_id=teacher_id, slot__exam_date__session=session).select_related('slot__exam_date').first()
    if b is None:
        raise AllocationValidationError('Booking not found or not yours to cancel.')
    s = b.slot
    if b.auto_assigned or timezone.now() >= s.exam_date.booking_deadline:
        raise AllocationValidationError('Cancellation deadline passed or duty was automatically assigned.')
    if s.filled_positions <= 0:
        raise AllocationValidationError('Invalid slot counter; administrator review required.')
    b.delete()
    s.filled_positions -= 1
    s.save(update_fields=['filled_positions'])
    Notification.objects.create(teacher_id=teacher_id, activity='cancelled', message=f'You cancelled {s.shift} on {s.exam_date.date}.')


@transaction.atomic
def assign_v2(session_id, now=None):
    """Reconcile all expired dates; reserve a feasible completion for future dates."""
    session = Session.objects.select_for_update().get(pk=session_id)
    if session.status != 'active':
        return 0
    now = now or timezone.now()
    policy, slots, targets, capacities, fixed = load_state(session)
    proposed = _solve(targets, capacities, fixed)
    pending = [(t, slots[s]) for pairs in proposed.values() for t,s in pairs if slots[s].exam_date.booking_deadline <= now]
    Booking.objects.bulk_create([Booking(teacher_id=t, slot=s, auto_assigned=True) for t,s in pending])
    Notification.objects.bulk_create([Notification(teacher_id=t, activity='auto_assigned', message=f'You were auto-assigned to {s.shift} shift on {s.exam_date.date}.') for t,s in pending])
    counts = Counter(s.pk for _,s in pending)
    for sid, n in counts.items():
        slots[sid].filled_positions += n
    Slot.objects.bulk_update([slots[sid] for sid in counts], ['filled_positions'])
    if all(s.exam_date.booking_deadline <= now and s.filled_positions == s.total_positions for s in slots.values()):
        session.status = 'completed'
        session.save(update_fields=['status'])
    return len(pending)
