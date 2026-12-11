from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import student_required
from audit.utils import log_audit
from notifications.models import notify_staff_reviewers, notify_user

from .forms import QueryMessageForm, StudentQueryForm
from .models import QueryMessage, StudentQuery


@login_required
def query_list_view(request):
    """Section 11: Student 'Ask Admin' list or Admin 'Query Management' inbox."""
    status_q = request.GET.get('status', '').strip()
    cat_q = request.GET.get('category', '').strip()
    search = request.GET.get('q', '').strip()

    if request.user.is_staff_reviewer:
        qs = StudentQuery.objects.select_related('student__academic_year', 'student__department', 'project')
    else:
        qs = StudentQuery.objects.filter(student=request.user.student_profile).select_related('project')

    if status_q:
        qs = qs.filter(status=status_q)
    if cat_q:
        qs = qs.filter(category=cat_q)
    if search:
        qs = qs.filter(
            Q(query_id__icontains=search)
            | Q(subject__icontains=search)
            | Q(description__icontains=search)
            | Q(student__full_name__icontains=search)
            | Q(student__enrollment_number__icontains=search)
        )

    counts = {
        'open': qs.filter(status=StudentQuery.STATUS_OPEN).count(),
        'in_progress': qs.filter(status=StudentQuery.STATUS_IN_PROGRESS).count(),
        'answered': qs.filter(status=StudentQuery.STATUS_ANSWERED).count(),
        'resolved': qs.filter(status=StudentQuery.STATUS_RESOLVED).count(),
    }

    return render(
        request,
        'queries/query_list.html',
        {
            'queries': qs.order_by('-updated_at'),
            'counts': counts,
            'status_q': status_q,
            'cat_q': cat_q,
            'search': search,
            'status_choices': StudentQuery.STATUS_CHOICES,
            'category_choices': StudentQuery.CATEGORY_CHOICES,
        },
    )


@student_required
def query_create_view(request):
    """Student raises a new Ask Admin query."""
    student = request.user.student_profile
    form = StudentQueryForm(request.POST or None, request.FILES or None, student=student)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            q = form.save(commit=False)
            q.student = student
            q.status = StudentQuery.STATUS_OPEN
            q.save()

            QueryMessage.objects.create(
                query=q,
                sender=request.user,
                message=q.description,
                attachment=q.attachment,
            )

        log_audit(request.user, 'QUERY_CREATED', f'Student raised query {q.query_id}: {q.subject}', 'StudentQuery', q.id, request=request)
        notify_staff_reviewers(
            title=f'New Student Query ({q.query_id})',
            message=f'{student.full_name} ({student.enrollment_number}): {q.subject}',
            category='QUERY',
            link_url=f'/queries/{q.query_id}/',
            sender=request.user,
        )
        messages.success(request, f'Your query {q.query_id} has been submitted.')
        return redirect('queries:detail', query_id=q.query_id)

    return render(request, 'queries/query_create.html', {'form': form})


@login_required
def query_detail_view(request, query_id):
    """Conversation-style support ticket interface for StudentQuery."""
    q = get_object_or_404(
        StudentQuery.objects.select_related('student__user', 'student__department', 'project'),
        query_id=query_id,
    )
    if not request.user.is_staff_reviewer and q.student.user_id != request.user.id:
        raise PermissionDenied('You do not have permission to view this query.')

    form = QueryMessageForm(request.POST or None, request.FILES or None)
    if request.method == 'POST':
        new_status = request.POST.get('set_status', '').strip()
        if request.user.is_staff_reviewer and new_status in dict(StudentQuery.STATUS_CHOICES):
            q.status = new_status
            q.resolved_at = timezone.now() if new_status == StudentQuery.STATUS_RESOLVED else None
            q.save(update_fields=['status', 'resolved_at', 'updated_at'])
            log_audit(request.user, 'QUERY_STATUS_UPDATED', f'Updated {q.query_id} status to {new_status}.', 'StudentQuery', q.id, request=request)
            if not request.POST.get('message', '').strip():
                messages.info(request, f'Query status updated to {q.get_status_display()}.')
                return redirect('queries:detail', query_id=q.query_id)

        if form.is_valid() and form.cleaned_data.get('message', '').strip():
            msg = form.save(commit=False)
            msg.query = q
            msg.sender = request.user
            msg.save()

            if request.user.is_staff_reviewer:
                if not new_status:
                    q.status = StudentQuery.STATUS_ANSWERED
                q.save(update_fields=['status', 'updated_at'])
                notify_user(
                    q.student.user,
                    title=f'{request.user.get_role_display()} Replied to Query {q.query_id}',
                    message=f'Response on "{q.subject}": {msg.message[:140]}',
                    category='QUERY',
                    link_url=f'/queries/{q.query_id}/',
                    sender=request.user,
                    send_email_copy=True,
                )
            else:
                if q.status == StudentQuery.STATUS_RESOLVED:
                    q.status = StudentQuery.STATUS_OPEN
                    q.resolved_at = None
                q.save(update_fields=['status', 'resolved_at', 'updated_at'])
                notify_staff_reviewers(
                    title=f'New Reply on Query {q.query_id}',
                    message=f'{q.student.full_name} replied to "{q.subject}".',
                    category='QUERY',
                    link_url=f'/queries/{q.query_id}/',
                    sender=request.user,
                )

            log_audit(request.user, 'QUERY_MESSAGE', f'Posted reply on query {q.query_id}.', 'StudentQuery', q.id, request=request)
            messages.success(request, 'Message sent.')
            return redirect('queries:detail', query_id=q.query_id)

    thread = q.messages.select_related('sender').order_by('created_at')
    return render(
        request,
        'queries/query_detail.html',
        {
            'query': q,
            'thread': thread,
            'form': form,
            'status_choices': StudentQuery.STATUS_CHOICES,
        },
    )
