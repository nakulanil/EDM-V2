"""Revalidate V2 drafts before activation; no direct status edits in admin."""
from django.db import transaction
from django.utils import timezone
from .models import Session, Teacher
from .allocation_v2_runtime import load_state, _solve
from .allocation_v2_validation import AllocationValidationError

@transaction.atomic
def activate_v2(session_id):
    # Serialize V2 activations even when different drafts are chosen.
    sessions = {s.pk:s for s in Session.objects.select_for_update().order_by('pk')}
    session = sessions.get(session_id)
    if session is None or not hasattr(session, 'allocation_policy') or session.status != 'upcoming':
        raise AllocationValidationError('Only an upcoming V2 draft can be activated.')
    if any(s.status == 'active' for s in sessions.values()):
        raise AllocationValidationError('Another session is active. Complete it first.')
    roster = list(Teacher.objects.filter(user__is_active=True).select_for_update().order_by('pk'))
    policy, slots, targets, capacities, fixed = load_state(session)
    if any(fixed.values()):
        raise AllocationValidationError('Draft already has bookings; administrator review required.')
    if any(s.exam_date.booking_deadline <= timezone.now() for s in slots.values()):
        raise AllocationValidationError('Booking deadline has passed. Recreate the draft.')
    for pool in policy.pools.all():
        rules = {r.category:(r.minimum,r.maximum) for r in pool.category_rules.all()}
        if not rules:
            raise AllocationValidationError('Pool has no category rules.')
        expected = {t.pk for t in roster if t.role in rules}
        rows = list(pool.teacher_allocations.all())
        if expected != {a.teacher_id for a in rows}:
            raise AllocationValidationError('Faculty roster changed. Recreate the draft.')
        if any(rules.get(a.category) != (a.minimum,a.maximum) for a in rows):
            raise AllocationValidationError('Pool rules changed. Recreate the draft.')
    _solve(targets, capacities, fixed)
    session.status = 'active'
    session.save(update_fields=['status'])
    return session
