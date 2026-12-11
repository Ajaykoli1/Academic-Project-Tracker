from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import admin_required
from audit.utils import log_audit
from students.models import AcademicYear, Department, StudentProfile

from .models import Notification


@login_required
def notification_list_view(request):
    """Section 13: In-app notification center for Admin and Students."""
    filter_type = request.GET.get('filter', 'all')
    qs = Notification.objects.filter(recipient=request.user)
    if filter_type == 'unread':
        qs = qs.filter(is_read=False)

    return render(
        request,
        'notifications/notification_list.html',
        {
            'notifications': qs.order_by('-created_at')[:100],
            'filter_type': filter_type,
        },
    )


@login_required
def mark_read_view(request, notif_id):
    notif = get_object_or_404(Notification, id=notif_id, recipient=request.user)
    notif.mark_read()
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        unread = Notification.objects.filter(recipient=request.user, is_read=False).count()
        return JsonResponse({'ok': True, 'unread_count': unread})
    if notif.link_url:
        return redirect(notif.link_url)
    return redirect('notifications:list')


@login_required
def mark_all_read_view(request):
    if request.method == 'POST':
        Notification.objects.filter(recipient=request.user, is_read=False).update(
            is_read=True,
            read_at=timezone.now(),
        )
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'unread_count': 0})
        messages.success(request, 'All notifications marked as read.')
    return redirect('notifications:list')


@admin_required
def admin_bulk_notification_view(request):
    """Section 19.I: Bulk Notifications & Announcements to All / Year / Section / Specific Students."""
    academic_years = AcademicYear.objects.all()
    departments = Department.objects.all()
    students = StudentProfile.objects.select_related('user', 'academic_year', 'department').filter(user__is_active=True)

    if request.method == 'POST':
        target_scope = request.POST.get('target_scope', 'ALL')
        year_id = request.POST.get('academic_year')
        dept_id = request.POST.get('department')
        section_label = request.POST.get('section_label', '').strip().upper()
        selected_student_ids = request.POST.getlist('student_ids')
        title = request.POST.get('title', '').strip()
        message = request.POST.get('message', '').strip()

        if not title or not message:
            messages.error(request, 'Both announcement title and message are required.')
            return redirect('notifications:admin_bulk')

        recipients_qs = StudentProfile.objects.select_related('user').filter(user__is_active=True)
        if target_scope == 'YEAR' and year_id:
            recipients_qs = recipients_qs.filter(academic_year_id=year_id)
        elif target_scope == 'SECTION':
            if year_id:
                recipients_qs = recipients_qs.filter(academic_year_id=year_id)
            if dept_id:
                recipients_qs = recipients_qs.filter(department_id=dept_id)
            if section_label:
                recipients_qs = recipients_qs.filter(section_label__iexact=section_label)
        elif target_scope == 'SPECIFIC' and selected_student_ids:
            recipients_qs = recipients_qs.filter(id__in=selected_student_ids)

        notifs = [
            Notification(
                recipient=sp.user,
                sender=request.user,
                title=title,
                message=message,
                category='ANNOUNCEMENT',
                link_url='/notifications/',
            )
            for sp in recipients_qs
        ]
        if notifs:
            Notification.objects.bulk_create(notifs)

        log_audit(
            request.user,
            'BULK_ANNOUNCEMENT',
            f'Sent bulk notification "{title}" to {len(notifs)} student(s) (scope: {target_scope}).',
            'Notification',
            '',
            request=request,
        )
        messages.success(request, f'Announcement sent to {len(notifs)} student(s).')
        return redirect('notifications:admin_bulk')

    return render(
        request,
        'notifications/admin_bulk.html',
        {
            'academic_years': academic_years,
            'departments': departments,
            'students': students,
        },
    )
