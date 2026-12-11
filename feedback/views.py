from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import staff_reviewer_required
from audit.utils import log_audit
from notifications.models import notify_staff_reviewers, notify_user
from projects.models import Project

from .forms import FeedbackCreateForm, FeedbackReplyForm
from .models import Feedback


@login_required
def feedback_list_view(request):
    """Section 10: Admin Feedback Dashboard (Pending/Resolved/Unaddressed) or Student Feedback Inbox."""
    status_q = request.GET.get('status', '').strip()
    priority_q = request.GET.get('priority', '').strip()
    search = request.GET.get('q', '').strip()

    if request.user.is_staff_reviewer:
        qs = Feedback.objects.select_related('project', 'student__academic_year', 'given_by')
    else:
        student = request.user.student_profile
        qs = Feedback.objects.filter(
            Q(student=student) | Q(project__team_members__student=student)
        ).distinct().select_related('project', 'student', 'given_by')

    if status_q:
        qs = qs.filter(status=status_q)
    if priority_q:
        qs = qs.filter(priority=priority_q)
    if search:
        qs = qs.filter(
            Q(project__project_id__icontains=search)
            | Q(project__title__icontains=search)
            | Q(student__full_name__icontains=search)
            | Q(description__icontains=search)
        )

    summary = {
        'total': qs.count(),
        'pending': qs.filter(status__in=[Feedback.STATUS_PENDING, Feedback.STATUS_CLARIFICATION]).count(),
        'addressed': qs.filter(status=Feedback.STATUS_ADDRESSED).count(),
        'resolved': qs.filter(status=Feedback.STATUS_RESOLVED).count(),
    }
    return render(
        request,
        'feedback/feedback_list.html',
        {
            'feedbacks': qs.order_by('-created_at'),
            'summary': summary,
            'status_q': status_q,
            'priority_q': priority_q,
            'search': search,
            'status_choices': Feedback.STATUS_CHOICES,
            'priority_choices': Feedback.PRIORITY_CHOICES,
        },
    )


@staff_reviewer_required
def feedback_create_view(request, project_id):
    """Admin or Faculty creates feedback for a specific project."""
    project = get_object_or_404(Project.objects.select_related('student__user'), project_id=project_id)
    form = FeedbackCreateForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        fb = form.save(commit=False)
        fb.project = project
        fb.student = project.student
        fb.given_by = request.user
        fb.save()

        notify_user(
            project.student.user,
            title=f'New Faculty Feedback ({fb.get_priority_display()} Priority)',
            message=f'Feedback on {project.project_id} ({fb.get_category_display()}): {fb.description[:150]}',
            category='FEEDBACK',
            link_url=f'/feedback/{fb.id}/',
            sender=request.user,
            send_email_copy=True,
        )
        log_audit(
            request.user,
            'FEEDBACK_GIVEN',
            f'Provided {fb.get_category_display()} feedback on {project.project_id}.',
            'Feedback',
            fb.id,
            request=request,
        )
        messages.success(request, f'Feedback added and {project.student.full_name} notified.')
        return redirect(request.POST.get('next') or f'/students/admin/student/{project.student.id}/')

    return render(request, 'feedback/feedback_create.html', {'form': form, 'project': project})


@login_required
def feedback_detail_view(request, feedback_id):
    """Read feedback, reply, ask clarification, mark addressed, upload revised work, or resolve."""
    fb = get_object_or_404(
        Feedback.objects.select_related('project', 'student__user', 'given_by'),
        id=feedback_id,
    )
    if not fb.project.has_student_access(request.user):
        raise PermissionDenied('You do not have permission to view this feedback.')

    form = FeedbackReplyForm(request.POST or None, request.FILES or None)
    if not request.user.is_staff_reviewer:
        form.fields['action_taken'].choices = [
            ('REPLY', 'Reply'),
            ('CLARIFICATION', 'Ask for Clarification'),
            ('MARK_ADDRESSED', 'Mark as Addressed'),
        ]

    if request.method == 'POST' and form.is_valid():
        reply = form.save(commit=False)
        reply.feedback = fb
        reply.author = request.user
        reply.save()

        act = reply.action_taken
        if act == 'CLARIFICATION':
            fb.status = Feedback.STATUS_CLARIFICATION
        elif act == 'MARK_ADDRESSED':
            fb.status = Feedback.STATUS_ADDRESSED
            fb.addressed_at = timezone.now()
        elif act == 'RESOLVED' and request.user.is_staff_reviewer:
            fb.status = Feedback.STATUS_RESOLVED
            fb.resolved_at = timezone.now()
        fb.save()

        if request.user.is_staff_reviewer:
            notify_user(
                fb.student.user,
                title='Update on Faculty Feedback',
                message=f'{request.user.display_name} replied to feedback #{fb.id} on {fb.project.project_id}.',
                category='FEEDBACK',
                link_url=f'/feedback/{fb.id}/',
                sender=request.user,
            )
        else:
            notify_staff_reviewers(
                title='Student Replied to Feedback',
                message=f'{fb.student.full_name} ({act}) on feedback #{fb.id} for {fb.project.project_id}.',
                category='FEEDBACK',
                link_url=f'/feedback/{fb.id}/',
                sender=request.user,
            )

        log_audit(
            request.user,
            'FEEDBACK_REPLY',
            f'{request.user.username} posted {act} on Feedback #{fb.id}.',
            'Feedback',
            fb.id,
            request=request,
        )
        messages.success(request, 'Response posted successfully.')
        return redirect('feedback:detail', feedback_id=fb.id)

    replies = fb.replies.select_related('author').order_by('created_at')
    return render(
        request,
        'feedback/feedback_detail.html',
        {'fb': fb, 'replies': replies, 'form': form},
    )
