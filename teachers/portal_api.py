"""JSON bridge for the exact college portal design.

All state is generated from existing Session/Slot/Booking/Teacher records. The
booking/cancellation endpoints delegate to the existing locked transactional
views, so the portal does not implement competing allocation logic.
"""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.contrib.messages import get_messages
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from django.core.exceptions import ValidationError

from teachers.models import Booking, Notification, Session, Slot, Teacher, PoolTeacherAllocation
from teachers import views as legacy_views


def _json_error(message, status=400):
    return JsonResponse({'ok': False, 'message': str(message)}, status=status)


def _teacher(request):
    if not request.user.is_authenticated:
        return None, _json_error('Please sign in to continue.', 401)
    teacher = getattr(request.user, 'teacher', None)
    if teacher is None:
        return None, _json_error('No teacher profile is linked to this account.', 403)
    return teacher, None


def _shift_timing(slot):
    exam_date = slot.exam_date
    if slot.shift == 'Morning':
        start, end = exam_date.morning_start, exam_date.morning_end
    else:
        start, end = exam_date.evening_start, exam_date.evening_end
    if start is None or end is None:
        return 'Time to be confirmed'
    return f'{start.strftime("%I:%M %p").lstrip("0")} – {end.strftime("%I:%M %p").lstrip("0")}'


def _display_date(date):
    return f'{date.strftime("%b")} {date.day}, {date.year}'


@require_GET
def portal_state(request):
    teacher, error = _teacher(request)
    if error:
        return error

    now = timezone.now()
    # Prefer the active academic session; only display completed reports
    # when there is no currently active session.
    session = (Session.objects.filter(status='active').order_by('-created_at').first()
               or Session.objects.filter(status='completed').order_by('-created_at').first())
    notification_items = list(
        Notification.objects.filter(teacher=teacher)
        .order_by('-created_at')[:30]
    )
    notifications = [
        {
            'id': str(n.pk),
            'title': {
                'booked': 'Slot Booked',
                'cancelled': 'Slot Cancelled',
                'auto_assigned': 'Auto Assigned',
            }.get(n.activity, n.activity.replace('_', ' ').title()),
            'message': n.message,
            'timestamp': timezone.localtime(n.created_at).strftime('%b. %-d, %Y, %-I:%M %p')
                         if n.created_at else '',
            'unread': not n.is_read,
        }
        for n in notification_items
    ]

    data = {
        'ok': True,
        'teacher': {
            'name': teacher.full_name,
            'role': teacher.get_role_display(),
            'role_code': teacher.role,
        },
        'session': None,
        'slots': [],
        'bookings': [],
        'notifications': notifications,
        'quotas': {'total': 0, 'before': 0, 'after': 0, 'relaxed': 0},
    }
    if session is None:
        return JsonResponse(data)

    policy = getattr(session, 'allocation_policy', None)
    v2 = policy is not None
    allocations = {a.pool.position: a for a in PoolTeacherAllocation.objects.filter(
        pool__policy=policy, teacher=teacher).select_related('pool')} if v2 else {}
    is_split = bool(policy.session_type == 'split') if v2 else bool(session.semester_type == 'even' and session.vacation_start_date)
    split_date = policy.split_date if v2 else session.vacation_start_date
    slots = list(Slot.objects.filter(exam_date__session=session)
                 .select_related('exam_date').order_by('exam_date__date', 'shift'))
    bookings = list(Booking.objects.filter(teacher=teacher, slot__exam_date__session=session)
                    .select_related('slot__exam_date')
                    .order_by('slot__exam_date__date', 'slot__shift'))
    booked = {b.slot_id: b for b in bookings}
    before_count = after_count = 0

    for booking in bookings:
        if is_split and booking.slot.exam_date.date >= split_date:
            after_count += 1
        else:
            before_count += 1

    deadlines = []
    for slot in slots:
        after = bool(is_split and slot.exam_date.date >= split_date)
        if v2:
            if (2 if after else 1) not in allocations and slot.pk not in booked:
                continue
        elif teacher.role == 'guest' and not after:
            continue
        deadline = slot.exam_date.booking_deadline
        deadlines.append(deadline)
        booking = booked.get(slot.pk)
        data['slots'].append({
            'id': slot.pk,
            'date': _display_date(slot.exam_date.date),
            'date_iso': slot.exam_date.date.isoformat(),
            'day': slot.exam_date.date.strftime('%A'),
            'shift': slot.shift,
            'timing': _shift_timing(slot),
            'seats': max(0, slot.total_positions - slot.filled_positions),
            'closed': (now >= deadline or session.status != 'active'),
            'can_book': (allocations.get(2 if after else 1) is not None and
                         (after_count if after else before_count) < allocations[2 if after else 1].final_duties) if v2 else teacher.role != 'deputy_superintendent',
            'deadline': deadline.isoformat(),
            'booked': booking is not None,
            'booking_id': booking.pk if booking else None,
            'phase': 'after' if after else 'before',
        })

    for booking in bookings:
        slot = booking.slot
        after = bool(is_split and slot.exam_date.date >= split_date)
        data['bookings'].append({
            'id': booking.pk,
            'slot_id': slot.pk,
            'date': _display_date(slot.exam_date.date),
            'date_iso': slot.exam_date.date.isoformat(),
            'day': slot.exam_date.date.strftime('%A'),
            'shift': slot.shift,
            'timing': _shift_timing(slot),
            'type': 'Auto-Assigned' if booking.auto_assigned else 'Self-Booked',
            'auto_assigned': booking.auto_assigned,
            'closed': now >= slot.exam_date.booking_deadline or session.status != 'active',
            'phase': 'after' if after else 'before',
        })

    before_quota = (0 if teacher.role == 'guest' and is_split
                    else max(0, teacher.final_duties) + before_count)
    after_quota = max(0, teacher.after_vacation_duties) + after_count if is_split else 0
    if v2:
        before_quota = allocations[1].final_duties if 1 in allocations else 0
        after_quota = allocations[2].final_duties if 2 in allocations else 0
    has_open = bool(session.status == 'active' and any(now < d for d in deadlines))
    mode = ('completed' if session.status == 'completed'
            else 'split' if has_open and is_split
            else 'single' if has_open
            else 'closed')
    open_deadlines = [d for d in deadlines if d > now]
    next_deadline = min(open_deadlines) if open_deadlines else (max(deadlines) if deadlines else None)
    total_quota = before_quota + after_quota
    data['quotas'] = {
        'total': total_quota,
        'before': before_quota,
        'after': after_quota,
        'relaxed': sum(a.practical_credits for a in allocations.values()) if v2 else teacher.relaxed_duties,
    }
    data['session'] = {
        'id': session.pk,
        'name': session.name,
        'mode': mode,
        'is_split': is_split,
        'allocation_v2': v2,
        'eligible_pools': sorted(allocations) if v2 else [],
        'can_book': bool(total_quota > before_count + after_count) if v2 else teacher.role != 'deputy_superintendent',
        'status': session.status,
        'deadline': next_deadline.isoformat() if next_deadline else None,
        'deadline_label': timezone.localtime(next_deadline).strftime('%b. %-d, %Y, %-I:%M %p')
                          if next_deadline else 'No booking deadline',
        'has_open_slots': has_open,
        'report_available': session.status == 'completed' and bool(bookings),
    }
    return JsonResponse(data)


@require_POST
def portal_login(request):
    form = AuthenticationForm(request=request, data=request.POST)
    if not form.is_valid():
        return _json_error('Incorrect username or password. Please try again.', 400)
    user = form.get_user()
    if not hasattr(user, 'teacher'):
        if user.is_staff or user.is_superuser:
            # The original teacher mock has no admin UI, so keep Django admin.
            login(request, user)
            return JsonResponse({'ok': True, 'admin_url': '/admin/'})
        return _json_error('No teacher profile is linked to this account.', 403)
    login(request, user)
    return JsonResponse({'ok': True, 'name': user.teacher.full_name})


def _legacy_messages(request):
    """Extract the result of the existing backend view without changing its rules."""
    result = list(get_messages(request))
    if not result:
        return False, 'The operation did not complete. Please refresh and try again.'
    last = result[-1]
    return last.level < messages.ERROR, str(last)


@require_POST
def portal_book(request, slot_id):
    _, error = _teacher(request)
    if error:
        return error
    # Original function takes the same request and uses transaction.atomic,
    # select_for_update, quota and capacity checks as before.
    response = legacy_views.book_slot(request, slot_id)
    if response.status_code != 302:
        return _json_error('Unable to complete booking.', 400)
    success, text = _legacy_messages(request)
    return JsonResponse({'ok': success, 'message': text}, status=200 if success else 409)


@require_POST
def portal_cancel(request, booking_id):
    _, error = _teacher(request)
    if error:
        return error
    response = legacy_views.cancel_booking(request, booking_id)
    if response.status_code != 302:
        return _json_error('Unable to cancel booking.', 400)
    success, text = _legacy_messages(request)
    return JsonResponse({'ok': success, 'message': text}, status=200 if success else 409)


@require_POST
def portal_notification_read(request, notification_id):
    teacher, error = _teacher(request)
    if error:
        return error
    Notification.objects.filter(pk=notification_id, teacher=teacher).update(is_read=True)
    return JsonResponse({'ok': True})


@require_POST
def portal_notifications_read_all(request):
    teacher, error = _teacher(request)
    if error:
        return error
    Notification.objects.filter(teacher=teacher, is_read=False).update(is_read=True)
    return JsonResponse({'ok': True})


@require_POST
def portal_forgot(request):
    # Reuse the verified OTP/email workflow already in production.
    username = request.POST.get('username', '').strip()
    if not username:
        return _json_error('Enter your username.')
    # Per-session anti-spam throttle for the new modal; production may use
    # stricter SMTP-level rate limiting as well.
    now = timezone.now()
    last = request.session.get('portal_otp_sent_at')
    if last:
        try:
            from datetime import datetime
            if (now - datetime.fromisoformat(last)) < timedelta(seconds=45):
                return _json_error('Please wait 45 seconds before requesting another OTP.', 429)
        except (ValueError, TypeError):
            pass
    response = legacy_views.forgot_password(request)
    success, message = _legacy_messages(request)
    if response.status_code == 302 and request.session.get('reset_username') == username:
        request.session['portal_otp_sent_at'] = now.isoformat()
        request.session['portal_otp_attempts'] = 0
        return JsonResponse({'ok': True, 'message': 'A 6-digit OTP was sent to your registered email address.'})
    return _json_error(message if not success else 'Could not send the OTP.')


@require_POST
def portal_reset(request):
    if int(request.session.get('portal_otp_attempts', 0)) >= 5:
        return _json_error('Too many attempts. Please request a new OTP.', 429)
    if not request.session.get('reset_username'):
        return _json_error('Your reset session has expired. Request another OTP.', 400)
    request.session['portal_otp_attempts'] = int(request.session.get('portal_otp_attempts', 0)) + 1
    response = legacy_views.forgot_password_verify(request)
    success, message = _legacy_messages(request)
    if response.status_code == 302 and not request.session.get('reset_username'):
        request.session.pop('portal_otp_attempts', None)
        request.session.pop('portal_otp_sent_at', None)
        return JsonResponse({'ok': True, 'message': 'Password reset successful. Please sign in.'})
    return _json_error(message if not success else 'Password reset was not completed.')


@require_POST
def portal_change_password(request):
    teacher, error = _teacher(request)
    if error:
        return error
    user = request.user
    old = request.POST.get('old_password', '')
    new = request.POST.get('new_password', '')
    confirm = request.POST.get('confirm_password', '')
    if not user.check_password(old):
        return _json_error('Incorrect current password.')
    if new != confirm:
        return _json_error('New password and confirmation do not match.')
    try:
        validate_password(new, user=user)
    except ValidationError as exc:
        return _json_error(' '.join(exc.messages))
    user.set_password(new)
    user.save(update_fields=['password'])
    # Keeps the same authenticated dashboard view, as in the supplied HTML.
    update_session_auth_hash(request, user)
    return JsonResponse({'ok': True, 'message': 'Your password has been changed.'})


@require_GET
def portal_report(request):
    teacher, error = _teacher(request)
    if error:
        return error
    session = (Session.objects.filter(status='completed',
                                      exam_dates__slots__booking__teacher=teacher)
               .distinct().order_by('-created_at').first())
    if session is None:
        return _json_error('No completed session duty report is available.', 404)
    bookings = list(Booking.objects.filter(
        teacher=teacher, slot__exam_date__session=session
    ).select_related('slot__exam_date').order_by('slot__exam_date__date', 'slot__shift'))
    if not bookings:
        return _json_error('There are no duties in this completed session.', 404)
    lines = [
        'DEEN DAYAL UPADHYAYA COLLEGE, UNIVERSITY OF DELHI',
        'EXAMINATION BRANCH — PERSONAL INVIGILATION DUTY REPORT',
        '====================================================================',
        f'Faculty Member : {teacher.full_name}',
        f'Designation    : {teacher.get_role_display()}',
        f'Session        : {session.name}',
        f'Total Duties   : {len(bookings)}',
        '--------------------------------------------------------------------',
        'S.No | Date          | Day       | Shift   | Timing             | Mode',
        '--------------------------------------------------------------------',
    ]
    for index, booking in enumerate(bookings, 1):
        slot = booking.slot
        d = slot.exam_date.date
        lines.append(f'{index:>4} | {_display_date(d):<13} | {d.strftime("%A"):<9} | '
                     f'{slot.shift:<7} | {_shift_timing(slot):<18} | '
                     f'{"Auto-Assigned" if booking.auto_assigned else "Self-Booked"}')
    lines.extend(['--------------------------------------------------------------------',
                  'Generated via DDUC Smart Exam Duty Management Portal'])
    response = HttpResponse('\n'.join(lines) + '\n', content_type='text/plain; charset=utf-8')
    import re
    safe_faculty_id = re.sub(r'[^a-zA-Z0-9_-]', '_', str(teacher.faculty_id))
    response['Content-Disposition'] = f'attachment; filename="DDUC_Duty_Report_{safe_faculty_id}.txt"'
    return response
