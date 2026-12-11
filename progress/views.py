from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import staff_reviewer_required, student_required
from audit.utils import log_audit
from notifications.models import notify_staff_reviewers, notify_user
from projects.models import Project

from .forms import ProgressUpdateForm
from .models import ProgressHistory, ProgressUpdate


def _build_snapshot(upd):
    return {
        'update_date': str(upd.update_date),
        'phase': upd.phase.name if upd.phase else '',
        'progress_percentage': float(upd.progress_percentage),
        'work_completed': upd.work_completed,
        'work_in_progress': upd.work_in_progress,
        'challenges_faced': upd.challenges_faced,
        'next_week_plan': upd.next_week_plan,
        'github_commit_url': upd.github_commit_url,
        'admin_comment': upd.admin_comment,
    }


@login_required
def progress_list_view(request, project_id=None):
    """Section 9: Chronological progress updates, historical audit trail, and progress line chart."""
    if project_id:
        project = get_object_or_404(Project, project_id=project_id)
        if not project.has_student_access(request.user):
            raise PermissionDenied('Access denied.')
    else:
        if request.user.is_staff_reviewer:
            updates = ProgressUpdate.objects.select_related('project__student', 'phase', 'submitted_by').order_by('-update_date', '-created_at')[:50]
            return render(request, 'progress/admin_all_progress.html', {'updates': updates})
        student = request.user.student_profile
        project = Project.objects.filter(Q(student=student) | Q(team_members__student=student)).distinct().first()
        if not project:
            messages.info(request, 'Register a project first to submit progress updates.')
            return redirect('projects:register')

    updates = project.progress_updates.select_related('phase', 'submitted_by', 'commented_by').order_by('-update_date', '-created_at')
    history_entries = project.progress_history.select_related('recorded_by', 'progress_update').order_by('-created_at')
    form = ProgressUpdateForm(project=project)

    return render(
        request,
        'progress/progress_list.html',
        {
            'project': project,
            'updates': updates,
            'history_entries': history_entries,
            'form': form,
        },
    )


@student_required
def progress_add_view(request, project_id):
    """Submit a new weekly progress update without overwriting any prior records."""
    project = get_object_or_404(Project, project_id=project_id)
    if not project.has_student_access(request.user):
        raise PermissionDenied('Access denied.')

    if project.status in (Project.STATUS_DRAFT, Project.STATUS_REJECTED):
        messages.warning(request, 'Please submit and get your project proposal approved before logging weekly progress.')
        return redirect('projects:detail', project_id=project.project_id)

    form = ProgressUpdateForm(request.POST or None, request.FILES or None, project=project)
    if request.method == 'POST' and form.is_valid():
        prev_upd = project.progress_updates.order_by('-update_date', '-created_at').first()
        prev_pct = prev_upd.progress_percentage if prev_upd else None

        with transaction.atomic():
            upd = form.save(commit=False)
            upd.project = project
            upd.submitted_by = request.user
            upd.save()

            ProgressHistory.objects.create(
                progress_update=upd,
                project=project,
                recorded_by=request.user,
                event_type=ProgressHistory.EVENT_CREATED,
                previous_percentage=prev_pct,
                new_percentage=upd.progress_percentage,
                snapshot=_build_snapshot(upd),
            )

            if upd.github_commit_url:
                project.github_last_updated_at = timezone.now()
                project.github_last_commit_note = upd.work_completed[:240]
            if project.status in (Project.STATUS_PROPOSAL_APPROVED, Project.STATUS_NOT_STARTED):
                project.status = Project.STATUS_IN_PROGRESS
            project.last_activity_at = timezone.now()
            project.save()
            project.recalculate_progress()

        log_audit(
            request.user,
            'PROGRESS_SUBMITTED',
            f'Submitted progress update ({upd.progress_percentage}%) for {project.project_id}.',
            'ProgressUpdate',
            upd.id,
            request=request,
        )
        notify_staff_reviewers(
            title='Weekly Progress Update Received',
            message=f'{project.student.full_name} logged a progress update ({upd.progress_percentage}%) for {project.project_id}.',
            category='PROGRESS',
            link_url=f'/students/admin/student/{project.student.id}/',
            sender=request.user,
        )
        messages.success(request, 'Progress update recorded in project history!')
        return redirect('progress:project_progress', project_id=project.project_id)

    return render(
        request,
        'progress/progress_form.html',
        {'form': form, 'project': project, 'is_edit': False},
    )


@student_required
def progress_edit_view(request, update_id):
    """Edit an existing progress update while preserving full immutable ProgressHistory audit trail."""
    upd = get_object_or_404(ProgressUpdate.objects.select_related('project'), id=update_id)
    project = upd.project
    if not project.has_student_access(request.user):
        raise PermissionDenied('Access denied.')

    old_pct = upd.progress_percentage
    form = ProgressUpdateForm(request.POST or None, request.FILES or None, instance=upd, project=project)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            edited = form.save()
            ProgressHistory.objects.create(
                progress_update=edited,
                project=project,
                recorded_by=request.user,
                event_type=ProgressHistory.EVENT_EDITED,
                previous_percentage=old_pct,
                new_percentage=edited.progress_percentage,
                snapshot=_build_snapshot(edited),
            )
            project.last_activity_at = timezone.now()
            project.save(update_fields=['last_activity_at'])
            project.recalculate_progress()

        log_audit(
            request.user,
            'PROGRESS_EDITED',
            f'Edited progress update #{upd.id} on {project.project_id} ({old_pct}% -> {edited.progress_percentage}%).',
            'ProgressUpdate',
            upd.id,
            request=request,
        )
        messages.success(request, 'Progress update updated; previous version preserved in audit history.')
        return redirect('progress:project_progress', project_id=project.project_id)

    return render(
        request,
        'progress/progress_form.html',
        {'form': form, 'project': project, 'upd': upd, 'is_edit': True},
    )


@staff_reviewer_required
def admin_progress_comment_view(request, update_id):
    """Admin or Faculty comments on a specific student progress update."""
    if request.method != 'POST':
        return redirect('progress:all_progress')

    upd = get_object_or_404(ProgressUpdate.objects.select_related('project__student__user'), id=update_id)
    comment = request.POST.get('admin_comment', '').strip()
    if comment:
        upd.admin_comment = comment
        upd.commented_by = request.user
        upd.commented_at = timezone.now()
        upd.save(update_fields=['admin_comment', 'commented_by', 'commented_at', 'updated_at'])

        ProgressHistory.objects.create(
            progress_update=upd,
            project=upd.project,
            recorded_by=request.user,
            event_type=ProgressHistory.EVENT_COMMENTED,
            previous_percentage=upd.progress_percentage,
            new_percentage=upd.progress_percentage,
            snapshot=_build_snapshot(upd),
        )
        notify_user(
            upd.project.student.user,
            title=f'{request.user.get_role_display()} Commented on Your Progress Update',
            message=f'{request.user.display_name} commented on your {upd.update_date} update: "{comment}"',
            category='PROGRESS',
            link_url=f'/progress/project/{upd.project.project_id}/',
            sender=request.user,
        )
        log_audit(
            request.user,
            'PROGRESS_COMMENTED',
            f'Admin commented on progress update #{upd.id} for {upd.project.project_id}.',
            'ProgressUpdate',
            upd.id,
            request=request,
        )
        messages.success(request, 'Comment posted on progress update.')

    return redirect(request.META.get('HTTP_REFERER', f'/progress/project/{upd.project.project_id}/'))
