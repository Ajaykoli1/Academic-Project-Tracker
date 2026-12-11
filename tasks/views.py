from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import admin_required
from audit.utils import log_audit
from notifications.models import notify_user
from projects.models import Project

from .forms import MilestoneForm, TaskForm
from .models import Milestone, Task


@login_required
def task_list_view(request, project_id=None):
    """Section 12: Task and Milestone Management board."""
    today = timezone.localdate()

    # Sync overdue tasks dynamically
    Task.objects.filter(
        status__in=[Task.STATUS_PENDING, Task.STATUS_IN_PROGRESS],
        due_date__lt=today,
    ).update(status=Task.STATUS_OVERDUE)

    project = None
    if project_id:
        project = get_object_or_404(Project, project_id=project_id)
        if not project.has_student_access(request.user):
            raise PermissionDenied('Access denied.')
        tasks_qs = project.tasks.select_related('assigned_to', 'created_by')
        milestones_qs = project.milestones.order_by('target_date')
    elif request.user.is_staff_reviewer:
        tasks_qs = Task.objects.select_related('project', 'assigned_to', 'created_by')
        milestones_qs = Milestone.objects.select_related('project').order_by('target_date')
    else:
        student = request.user.student_profile
        project = Project.objects.filter(Q(student=student) | Q(team_members__student=student)).distinct().first()
        if not project:
            messages.info(request, 'Register a project first to manage tasks and milestones.')
            return redirect('projects:register')
        tasks_qs = project.tasks.select_related('assigned_to', 'created_by')
        milestones_qs = project.milestones.order_by('target_date')

    counts = {
        'total': tasks_qs.count(),
        'completed': tasks_qs.filter(status=Task.STATUS_COMPLETED).count(),
        'pending': tasks_qs.filter(status__in=[Task.STATUS_PENDING, Task.STATUS_IN_PROGRESS]).count(),
        'overdue': tasks_qs.filter(status=Task.STATUS_OVERDUE).count(),
    }

    return render(
        request,
        'tasks/task_list.html',
        {
            'project': project,
            'tasks': tasks_qs.order_by('due_date'),
            'milestones': milestones_qs,
            'counts': counts,
            'task_form': TaskForm(),
            'milestone_form': MilestoneForm(),
        },
    )


@login_required
def task_create_view(request, project_id):
    """Create a project task (by Student or Admin)."""
    project = get_object_or_404(Project.objects.select_related('student__user'), project_id=project_id)
    if not project.has_student_access(request.user):
        raise PermissionDenied('Access denied.')

    if request.method == 'POST':
        form = TaskForm(request.POST)
        if form.is_valid():
            task = form.save(commit=False)
            task.project = project
            task.assigned_to = project.student
            task.created_by = request.user
            if task.due_date < timezone.localdate():
                task.status = Task.STATUS_OVERDUE
            task.save()
            project.recalculate_progress()
            log_audit(request.user, 'TASK_CREATED', f'Created task "{task.title}" on {project.project_id}.', 'Task', task.id, request=request)
            if request.user.is_staff_reviewer:
                notify_user(
                    project.student.user,
                    title='New Task Assigned',
                    message=f'{request.user.display_name} assigned task "{task.title}" (Due: {task.due_date}) for {project.project_id}.',
                    category='TASK',
                    link_url=f'/tasks/project/{project.project_id}/',
                    sender=request.user,
                )
            messages.success(request, f'Task "{task.title}" created.')
        else:
            messages.error(request, 'Invalid task data. Please check dates and fields.')

    return redirect(request.POST.get('next') or f'/tasks/project/{project.project_id}/')


@login_required
def task_update_status_view(request, task_id):
    """Update task status and submit completion evidence (supports standard POST and Fetch API)."""
    task = get_object_or_404(Task.objects.select_related('project'), id=task_id)
    if not task.project.has_student_access(request.user):
        raise PermissionDenied('Access denied.')

    if request.method == 'POST':
        new_status = request.POST.get('status', Task.STATUS_COMPLETED)
        notes = request.POST.get('evidence_notes', '').strip()
        evidence_file = request.FILES.get('evidence_file')

        if new_status in dict(Task.STATUS_CHOICES):
            task.status = new_status
            if new_status == Task.STATUS_COMPLETED:
                task.completion_date = timezone.localdate()
            else:
                task.completion_date = None
            if notes:
                task.evidence_notes = notes
            if evidence_file:
                task.evidence_file = evidence_file
            task.save()

            task.project.last_activity_at = timezone.now()
            task.project.save(update_fields=['last_activity_at'])
            task.project.recalculate_progress()

            log_audit(
                request.user,
                'TASK_UPDATED',
                f'Updated task "{task.title}" to {task.get_status_display()}.',
                'Task',
                task.id,
                request=request,
            )

            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'ok': True, 'status': task.status, 'progress': float(task.project.overall_progress)})
            messages.success(request, f'Task "{task.title}" marked {task.get_status_display()}.')

    return redirect(request.META.get('HTTP_REFERER', f'/tasks/project/{task.project.project_id}/'))


@admin_required
def milestone_create_view(request, project_id):
    """Admin creates mandatory or tracked milestones for a project."""
    project = get_object_or_404(Project.objects.select_related('student__user'), project_id=project_id)
    if request.method == 'POST':
        form = MilestoneForm(request.POST)
        if form.is_valid():
            ms = form.save(commit=False)
            ms.project = project
            ms.created_by = request.user
            ms.save()
            notify_user(
                project.student.user,
                title='New Project Milestone Set',
                message=f'Milestone "{ms.title}" (Target: {ms.target_date}) added to {project.project_id}.',
                category='TASK',
                link_url=f'/tasks/project/{project.project_id}/',
                sender=request.user,
            )
            log_audit(request.user, 'MILESTONE_CREATED', f'Added milestone "{ms.title}" to {project.project_id}.', 'Milestone', ms.id, request=request)
            messages.success(request, f'Milestone "{ms.title}" added.')
    return redirect(request.POST.get('next') or f'/students/admin/student/{project.student.id}/')


@admin_required
def milestone_toggle_view(request, milestone_id):
    if request.method == 'POST':
        ms = get_object_or_404(Milestone.objects.select_related('project'), id=milestone_id)
        ms.is_completed = not ms.is_completed
        ms.completed_at = timezone.now() if ms.is_completed else None
        ms.save(update_fields=['is_completed', 'completed_at'])
        log_audit(
            request.user,
            'MILESTONE_TOGGLED',
            f'Milestone "{ms.title}" marked {"completed" if ms.is_completed else "incomplete"}.',
            'Milestone',
            ms.id,
            request=request,
        )
        messages.success(request, f'Milestone "{ms.title}" updated.')
    return redirect(request.META.get('HTTP_REFERER', 'projects:admin_tracker'))
