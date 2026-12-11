from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import admin_required, student_required
from audit.utils import log_audit
from notifications.models import notify_staff_reviewers, notify_user
from projects.models import Project, ProjectDocument

from .forms import PhaseSubmissionForm
from .models import PhaseSubmission, ProjectPhase


@login_required
def project_phases_view(request, project_id=None):
    """Section 8: Visual 10-phase lifecycle timeline, submissions, and review controls."""
    if project_id:
        project = get_object_or_404(Project, project_id=project_id)
        if not project.has_student_access(request.user):
            raise PermissionDenied('Access denied.')
    else:
        if request.user.is_admin_user:
            return redirect('projects:admin_tracker')
        student = request.user.student_profile
        project = Project.objects.filter(Q(student=student) | Q(team_members__student=student)).distinct().first()
        if not project:
            messages.info(request, 'Register a project first to view project phases.')
            return redirect('projects:register')

    phases = project.phases.prefetch_related('submissions__submitted_by', 'submissions__reviewed_by', 'documents').order_by('phase_number')
    submission_form = PhaseSubmissionForm()
    return render(
        request,
        'phases/project_phases.html',
        {'project': project, 'phases': phases, 'submission_form': submission_form},
    )


@student_required
def phase_submit_view(request, phase_id):
    """Student submits deliverables for an unlocked phase. Students cannot approve their own submissions."""
    phase = get_object_or_404(ProjectPhase.objects.select_related('project'), id=phase_id)
    project = phase.project
    if not project.has_student_access(request.user):
        raise PermissionDenied('Access denied.')

    if phase.status == ProjectPhase.STATUS_LOCKED:
        messages.error(request, f'Phase {phase.phase_number} is locked until the previous mandatory phase is approved.')
        return redirect('phases:project_phases', project_id=project.project_id)

    if phase.status == ProjectPhase.STATUS_APPROVED:
        messages.info(request, f'Phase {phase.phase_number} is already approved.')
        return redirect('phases:project_phases', project_id=project.project_id)

    if request.method == 'POST':
        form = PhaseSubmissionForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                version = phase.submissions.count() + 1
                sub = form.save(commit=False)
                sub.phase = phase
                sub.submitted_by = request.user
                sub.version = version
                sub.details = {'key_findings': form.cleaned_data.get('key_findings', '')}
                sub.status = PhaseSubmission.STATUS_SUBMITTED
                sub.save()

                doc_file = form.cleaned_data.get('supporting_document')
                if doc_file:
                    ProjectDocument.objects.create(
                        project=project,
                        phase=phase,
                        uploaded_by=request.user,
                        document_type='OTHER',
                        title=f'Phase {phase.phase_number} Deliverable (v{version})',
                        file=doc_file,
                    )

                phase.status = ProjectPhase.STATUS_SUBMITTED
                if not phase.start_date:
                    phase.start_date = timezone.localdate()
                phase.save(update_fields=['status', 'start_date', 'updated_at'])

                if project.status in (Project.STATUS_PROPOSAL_APPROVED, Project.STATUS_NOT_STARTED):
                    project.status = Project.STATUS_IN_PROGRESS
                project.last_activity_at = timezone.now()
                project.save(update_fields=['status', 'last_activity_at', 'updated_at'])

            log_audit(
                request.user,
                'PHASE_SUBMITTED',
                f'Submitted Phase {phase.phase_number} ({phase.name}) v{version} for {project.project_id}.',
                'ProjectPhase',
                phase.id,
                request=request,
            )
            notify_staff_reviewers(
                title=f'Phase {phase.phase_number} Submission Received',
                message=f'{project.student.full_name} submitted Phase {phase.phase_number} ({phase.name}) for {project.project_id}.',
                category='PHASE',
                link_url=f'/phases/project/{project.project_id}/',
                sender=request.user,
            )
            messages.success(request, f'Phase {phase.phase_number} submitted for Administrator review.')
        else:
            messages.error(request, 'Please check the form fields and uploaded file.')

    return redirect('phases:project_phases', project_id=project.project_id)


@admin_required
def admin_phase_review_view(request, phase_id):
    """Admin approves, rejects, requests modifications, or overrides phase progression with recorded reason."""
    if request.method != 'POST':
        return redirect('projects:admin_tracker')

    phase = get_object_or_404(ProjectPhase.objects.select_related('project__student__user'), id=phase_id)
    project = phase.project
    action = request.POST.get('action', '').strip()
    remarks = request.POST.get('remarks', '').strip()
    latest_sub = phase.submissions.order_by('-version').first()

    if action == 'approve':
        phase.status = ProjectPhase.STATUS_APPROVED
        phase.actual_completion_date = timezone.localdate()
        phase.faculty_remarks = remarks or 'Approved by Administrator.'
        phase.approved_by = request.user
        phase.approved_at = timezone.now()
        phase.save()

        if latest_sub:
            latest_sub.status = PhaseSubmission.STATUS_APPROVED
            latest_sub.admin_remarks = phase.faculty_remarks
            latest_sub.reviewed_by = request.user
            latest_sub.reviewed_at = timezone.now()
            latest_sub.save()

        unlocked = phase.unlock_next_phase()
        if phase.phase_number == 10:
            project.status = Project.STATUS_COMPLETED
            project.actual_completion_date = timezone.localdate()
            project.is_archived = True
            project.save(update_fields=['status', 'actual_completion_date', 'is_archived', 'updated_at'])
        elif project.status in (Project.STATUS_PROPOSAL_PENDING, Project.STATUS_PROPOSAL_APPROVED, Project.STATUS_NOT_STARTED):
            project.status = Project.STATUS_IN_PROGRESS
            project.save(update_fields=['status', 'updated_at'])

        project.recalculate_progress()
        notify_user(
            project.student.user,
            title=f'Phase {phase.phase_number} Approved',
            message=f'Phase {phase.phase_number} ({phase.name}) for {project.project_id} was approved.'
            + (f' Phase {unlocked.phase_number} is now unlocked.' if unlocked else ''),
            category='PHASE',
            link_url=f'/phases/project/{project.project_id}/',
            sender=request.user,
            send_email_copy=True,
        )
        log_audit(request.user, 'PHASE_APPROVED', f'Approved Phase {phase.phase_number} for {project.project_id}.', 'ProjectPhase', phase.id, request=request)
        messages.success(request, f'Phase {phase.phase_number} approved.')

    elif action in ('modify', 'reject'):
        new_status = (
            ProjectPhase.STATUS_MODIFICATION_REQUESTED
            if action == 'modify'
            else ProjectPhase.STATUS_REJECTED
        )
        phase.status = new_status
        phase.faculty_remarks = remarks or ('Modifications requested.' if action == 'modify' else 'Submission rejected.')
        phase.save(update_fields=['status', 'faculty_remarks', 'updated_at'])

        if latest_sub:
            latest_sub.status = (
                PhaseSubmission.STATUS_MODIFICATION_REQUESTED
                if action == 'modify'
                else PhaseSubmission.STATUS_REJECTED
            )
            latest_sub.admin_remarks = phase.faculty_remarks
            latest_sub.reviewed_by = request.user
            latest_sub.reviewed_at = timezone.now()
            latest_sub.save()

        notify_user(
            project.student.user,
            title=f'Phase {phase.phase_number}: {"Modifications Requested" if action == "modify" else "Rejected"}',
            message=f'Admin reviewed Phase {phase.phase_number} ({phase.name}): {phase.faculty_remarks}',
            category='PHASE',
            link_url=f'/phases/project/{project.project_id}/',
            sender=request.user,
        )
        log_audit(
            request.user,
            f'PHASE_{action.upper()}',
            f'Marked Phase {phase.phase_number} of {project.project_id} as {new_status}.',
            'ProjectPhase',
            phase.id,
            request=request,
        )
        messages.warning(request, f'Phase {phase.phase_number} updated to {phase.get_status_display()}.')

    elif action == 'override_unlock':
        override_reason = request.POST.get('override_reason', '').strip() or remarks
        if not override_reason:
            messages.error(request, 'A recorded reason is required to override phase progression.')
            return redirect(request.META.get('HTTP_REFERER', f'/phases/project/{project.project_id}/'))

        phase.status = ProjectPhase.STATUS_NOT_STARTED
        phase.admin_override = True
        phase.override_reason = override_reason
        if not phase.start_date:
            phase.start_date = timezone.localdate()
        phase.save()
        log_audit(
            request.user,
            'PHASE_OVERRIDE_UNLOCK',
            f'Admin overrode lock on Phase {phase.phase_number} for {project.project_id}. Reason: {override_reason}',
            'ProjectPhase',
            phase.id,
            request=request,
        )
        notify_user(
            project.student.user,
            title=f'Phase {phase.phase_number} Unlocked (Admin Override)',
            message=f'Admin unlocked Phase {phase.phase_number} ({phase.name}). Reason: {override_reason}',
            category='PHASE',
            link_url=f'/phases/project/{project.project_id}/',
            sender=request.user,
        )
        messages.info(request, f'Phase {phase.phase_number} unlocked via recorded Admin override.')

    return redirect(request.META.get('HTTP_REFERER', f'/phases/project/{project.project_id}/'))
