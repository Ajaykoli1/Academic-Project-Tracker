import io
import json
import mimetypes
import os
import urllib.request
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from accounts.decorators import admin_required, staff_reviewer_required, student_required
from audit.utils import log_audit
from notifications.models import notify_admins, notify_user
from phases.models import ProjectPhase, initialize_project_phases
from students.models import AcademicYear, Department, FacultyMentor, StudentProfile
from tasks.models import Milestone

from .forms import (
    ProjectCategoryForm,
    ProjectDocumentForm,
    ProjectGitHubForm,
    ProjectRegistrationForm,
    ProjectShowcaseForm,
)
from .models import (
    Project,
    ProjectCategory,
    ProjectDocument,
    ProjectShowcase,
    ProjectTeamMember,
    ProposalHistory,
)


def _snapshot_project(project):
    return {
        'project_id': project.project_id,
        'title': project.title,
        'category': project.category.name if project.category else '',
        'domain': project.domain,
        'problem_statement': project.problem_statement,
        'technology_stack': project.technology_stack,
        'expected_completion_date': str(project.expected_completion_date or ''),
        'status': project.status,
    }


def _sync_team_members(project, enrollments_text):
    if project.project_type != Project.TYPE_TEAM or not enrollments_text:
        return
    codes = [c.strip().upper() for c in enrollments_text.split(',') if c.strip()]
    for code in codes:
        if code == project.student.enrollment_number:
            continue
        member = StudentProfile.objects.filter(enrollment_number__iexact=code).first()
        if member:
            ProjectTeamMember.objects.get_or_create(
                project=project,
                student=member,
                defaults={'role': 'Team Member'},
            )


@student_required
def project_register_view(request):
    """Section 7: Project Registration Module supporting Draft save and Proposal Submission."""
    student = request.user.student_profile
    existing_count = Project.objects.filter(student=student).exclude(status=Project.STATUS_REJECTED).count()

    if existing_count >= 1 and not student.allow_multiple_projects:
        existing_project = Project.objects.filter(student=student).order_by('-updated_at').first()
        messages.info(
            request,
            'One Student, One Project policy is active: you already have a registered project.',
        )
        return redirect('projects:detail', project_id=existing_project.project_id)

    initial = {'academic_year': student.academic_year}
    form = ProjectRegistrationForm(request.POST or None, request.FILES or None, initial=initial)

    if request.method == 'POST' and form.is_valid():
        action = request.POST.get('submit_action', 'submit')
        is_draft = action == 'draft'

        with transaction.atomic():
            project = form.save(commit=False)
            project.student = student
            project.assigned_mentor = student.assigned_mentor
            project.status = Project.STATUS_DRAFT if is_draft else Project.STATUS_PROPOSAL_PENDING
            project.last_activity_at = timezone.now()
            project.save()

            _sync_team_members(project, form.cleaned_data.get('team_member_enrollments', ''))
            initialize_project_phases(project, proposal_approved=False)

            ref_file = form.cleaned_data.get('reference_document')
            if ref_file:
                ProjectDocument.objects.create(
                    project=project,
                    uploaded_by=request.user,
                    document_type='REFERENCE',
                    title=f'Reference Document - {project.project_id}',
                    file=ref_file,
                )

            ProposalHistory.objects.create(
                project=project,
                version=1,
                action='DRAFT_SAVED' if is_draft else 'SUBMITTED',
                remarks='Initial project draft saved.' if is_draft else 'Initial project proposal submitted.',
                snapshot=_snapshot_project(project),
                acted_by=request.user,
            )

        log_audit(
            request.user,
            'PROJECT_DRAFT_SAVED' if is_draft else 'PROPOSAL_SUBMITTED',
            f'{project.project_id} ({project.title}) {"saved as draft" if is_draft else "submitted for approval"}.',
            'Project',
            project.id,
            request=request,
        )

        if not is_draft:
            notify_admins(
                title='New Project Proposal Submitted',
                message=f'{student.full_name} ({student.enrollment_number}) submitted proposal "{project.title}" ({project.project_id}).',
                category='PROPOSAL',
                link_url=f'/students/admin/student/{student.id}/',
                sender=request.user,
            )
            messages.success(request, f'Proposal {project.project_id} submitted successfully and sent for Admin approval.')
        else:
            messages.success(request, f'Project {project.project_id} saved as draft.')

        return redirect('projects:detail', project_id=project.project_id)

    return render(
        request,
        'projects/register.html',
        {'form': form, 'student': student, 'is_edit': False},
    )


@student_required
def student_my_project_view(request):
    student = request.user.student_profile
    project = (
        Project.objects.filter(Q(student=student) | Q(team_members__student=student))
        .distinct()
        .order_by('-updated_at')
        .first()
    )
    if not project:
        messages.info(request, 'You have not registered a project yet. Register your project below.')
        return redirect('projects:register')
    return redirect('projects:detail', project_id=project.project_id)


@login_required
def project_detail_view(request, project_id):
    project = get_object_or_404(
        Project.objects.select_related('student__user', 'student__department', 'academic_year', 'category', 'assigned_mentor'),
        project_id=project_id,
    )
    if not project.has_student_access(request.user):
        raise PermissionDenied('You do not have permission to view this project.')

    phases = project.phases.prefetch_related('submissions').order_by('phase_number')
    proposal_history = project.proposal_history.select_related('acted_by').order_by('-created_at')
    documents = project.documents.select_related('phase', 'uploaded_by').order_by('-uploaded_at')[:8]
    team_members = project.team_members.select_related('student')
    github_form = ProjectGitHubForm(
        initial={
            'github_repo_url': project.github_repo_url,
            'github_last_commit_note': project.github_last_commit_note,
        }
    )
    evaluation = getattr(project, 'evaluation', None)
    if evaluation and not request.user.is_admin_user and not evaluation.is_published:
        evaluation = None

    return render(
        request,
        'projects/detail.html',
        {
            'project': project,
            'phases': phases,
            'proposal_history': proposal_history,
            'documents': documents,
            'team_members': team_members,
            'github_form': github_form,
            'evaluation': evaluation,
        },
    )


@student_required
def project_edit_view(request, project_id):
    """Allow student to edit & resubmit Draft or Modification-Requested proposals."""
    project = get_object_or_404(Project, project_id=project_id)
    if not project.has_student_access(request.user):
        raise PermissionDenied('Access denied.')

    if project.status not in (
        Project.STATUS_DRAFT,
        Project.STATUS_MODIFICATION_REQUESTED,
        Project.STATUS_NOT_STARTED,
    ):
        messages.warning(request, 'Only Draft or Modification-Requested proposals can be edited here.')
        return redirect('projects:detail', project_id=project.project_id)

    form = ProjectRegistrationForm(request.POST or None, request.FILES or None, instance=project)
    if request.method == 'POST' and form.is_valid():
        action = request.POST.get('submit_action', 'submit')
        is_draft = action == 'draft'
        was_mod = project.status == Project.STATUS_MODIFICATION_REQUESTED

        with transaction.atomic():
            project = form.save(commit=False)
            project.status = Project.STATUS_DRAFT if is_draft else Project.STATUS_PROPOSAL_PENDING
            project.last_activity_at = timezone.now()
            project.save()

            _sync_team_members(project, form.cleaned_data.get('team_member_enrollments', ''))

            ref_file = form.cleaned_data.get('reference_document')
            if ref_file:
                ProjectDocument.objects.create(
                    project=project,
                    uploaded_by=request.user,
                    document_type='REFERENCE',
                    title=f'Updated Reference - {project.project_id}',
                    file=ref_file,
                )

            ver = project.proposal_history.count() + 1
            hist_action = 'DRAFT_SAVED' if is_draft else ('RESUBMITTED' if was_mod else 'SUBMITTED')
            ProposalHistory.objects.create(
                project=project,
                version=ver,
                action=hist_action,
                remarks='Proposal updated by student.',
                snapshot=_snapshot_project(project),
                acted_by=request.user,
            )

        log_audit(
            request.user,
            f'PROJECT_{hist_action}',
            f'Project {project.project_id} {hist_action.lower()}.',
            'Project',
            project.id,
            request=request,
        )
        if not is_draft:
            notify_admins(
                title='Proposal Submitted / Resubmitted',
                message=f'{project.student.full_name} submitted proposal {project.project_id}: {project.title}.',
                category='PROPOSAL',
                link_url=f'/students/admin/student/{project.student.id}/',
                sender=request.user,
            )
            messages.success(request, 'Proposal submitted for Administrator review.')
        else:
            messages.success(request, 'Draft updated.')
        return redirect('projects:detail', project_id=project.project_id)

    return render(
        request,
        'projects/register.html',
        {'form': form, 'project': project, 'student': project.student, 'is_edit': True},
    )


@admin_required
def admin_proposal_action_view(request, project_id):
    """Admin proposal decisions, lifecycle transitions, reopening, and showcase approval."""
    if request.method != 'POST':
        return redirect('projects:detail', project_id=project_id)

    project = get_object_or_404(Project, project_id=project_id)
    decision = request.POST.get('decision', '').strip()
    remarks = request.POST.get('remarks', '').strip()
    ver = project.proposal_history.count() + 1

    if decision == 'approve':
        project.status = Project.STATUS_IN_PROGRESS
        project.admin_remarks = remarks or 'Proposal approved. Proceed with Phase 2.'
        project.last_activity_at = timezone.now()
        project.save(update_fields=['status', 'admin_remarks', 'last_activity_at', 'updated_at'])

        phase1 = project.phases.filter(phase_number=1).first()
        if phase1:
            phase1.status = ProjectPhase.STATUS_APPROVED
            phase1.actual_completion_date = timezone.localdate()
            phase1.approved_by = request.user
            phase1.approved_at = timezone.now()
            phase1.faculty_remarks = remarks or 'Proposal approved.'
            phase1.save()
            phase1.unlock_next_phase()

        project.recalculate_progress()
        ProposalHistory.objects.create(
            project=project,
            version=ver,
            action='APPROVED',
            remarks=project.admin_remarks,
            snapshot=_snapshot_project(project),
            acted_by=request.user,
        )
        notify_user(
            project.student.user,
            title='Project Proposal Approved!',
            message=f'Your project "{project.title}" ({project.project_id}) has been approved. Phase 2 is now unlocked.',
            category='PROPOSAL',
            link_url=f'/phases/project/{project.project_id}/',
            sender=request.user,
            send_email_copy=True,
        )
        log_audit(request.user, 'PROPOSAL_APPROVED', f'Approved proposal {project.project_id}.', 'Project', project.id, request=request)
        messages.success(request, f'Proposal {project.project_id} approved and Phase 2 unlocked.')

    elif decision == 'modify':
        project.status = Project.STATUS_MODIFICATION_REQUESTED
        project.admin_remarks = remarks or 'Modifications requested by Administrator.'
        project.save(update_fields=['status', 'admin_remarks', 'updated_at'])
        ProposalHistory.objects.create(
            project=project,
            version=ver,
            action='MODIFICATION_REQUESTED',
            remarks=project.admin_remarks,
            snapshot=_snapshot_project(project),
            acted_by=request.user,
        )
        notify_user(
            project.student.user,
            title='Proposal Modifications Requested',
            message=f'Admin requested modifications for {project.project_id}: {project.admin_remarks}',
            category='PROPOSAL',
            link_url=f'/projects/{project.project_id}/edit/',
            sender=request.user,
        )
        log_audit(request.user, 'PROPOSAL_MODIFICATION_REQUESTED', f'Requested modifications for {project.project_id}.', 'Project', project.id, request=request)
        messages.warning(request, f'Modification requested for {project.project_id}.')

    elif decision == 'reject':
        project.status = Project.STATUS_REJECTED
        project.admin_remarks = remarks or 'Proposal rejected.'
        project.save(update_fields=['status', 'admin_remarks', 'updated_at'])
        ProposalHistory.objects.create(
            project=project,
            version=ver,
            action='REJECTED',
            remarks=project.admin_remarks,
            snapshot=_snapshot_project(project),
            acted_by=request.user,
        )
        notify_user(
            project.student.user,
            title='Project Proposal Rejected',
            message=f'Your proposal {project.project_id} was rejected. Remarks: {project.admin_remarks}',
            category='PROPOSAL',
            link_url=f'/projects/{project.project_id}/',
            sender=request.user,
        )
        log_audit(request.user, 'PROPOSAL_REJECTED', f'Rejected proposal {project.project_id}.', 'Project', project.id, request=request)
        messages.error(request, f'Proposal {project.project_id} marked Rejected.')

    elif decision == 'complete':
        project.status = Project.STATUS_COMPLETED
        project.actual_completion_date = timezone.localdate()
        project.is_archived = True
        project.admin_remarks = remarks or project.admin_remarks
        project.save(update_fields=['status', 'actual_completion_date', 'is_archived', 'admin_remarks', 'updated_at'])
        phase10 = project.phases.filter(phase_number=10).first()
        if phase10 and phase10.status != ProjectPhase.STATUS_APPROVED:
            phase10.status = ProjectPhase.STATUS_APPROVED
            phase10.actual_completion_date = timezone.localdate()
            phase10.approved_by = request.user
            phase10.approved_at = timezone.now()
            phase10.save()
        project.recalculate_progress()
        notify_user(
            project.student.user,
            title='Project Marked Completed!',
            message=f'Congratulations! Project {project.project_id} has been verified and marked Completed.',
            category='PHASE',
            link_url=f'/projects/{project.project_id}/',
            sender=request.user,
        )
        log_audit(request.user, 'PROJECT_COMPLETED', f'Marked project {project.project_id} completed.', 'Project', project.id, request=request)
        messages.success(request, f'Project {project.project_id} marked Completed (100%).')

    elif decision == 'reopen':
        if not remarks:
            messages.error(request, 'A recorded reason is mandatory to reopen a project.')
            return redirect('students:admin_student_profile', student_id=project.student.id)
        project.status = Project.STATUS_IN_PROGRESS
        project.is_archived = False
        project.reopen_reason = remarks
        project.actual_completion_date = None
        project.save(update_fields=['status', 'is_archived', 'reopen_reason', 'actual_completion_date', 'updated_at'])
        project.recalculate_progress()
        ProposalHistory.objects.create(
            project=project,
            version=ver,
            action='REOPENED',
            remarks=remarks,
            snapshot=_snapshot_project(project),
            acted_by=request.user,
        )
        notify_user(
            project.student.user,
            title='Project Reopened',
            message=f'Project {project.project_id} was reopened by Admin. Reason: {remarks}',
            category='PROPOSAL',
            link_url=f'/projects/{project.project_id}/',
            sender=request.user,
        )
        log_audit(request.user, 'PROJECT_REOPENED', f'Reopened {project.project_id}: {remarks}', 'Project', project.id, request=request)
        messages.info(request, f'Project {project.project_id} reopened.')

    elif decision == 'on_hold':
        project.status = Project.STATUS_ON_HOLD
        project.admin_remarks = remarks or 'Project placed on hold.'
        project.save(update_fields=['status', 'admin_remarks', 'updated_at'])
        log_audit(request.user, 'PROJECT_ON_HOLD', f'Placed {project.project_id} on hold.', 'Project', project.id, request=request)
        messages.warning(request, f'Project {project.project_id} placed On Hold.')

    elif decision == 'under_review':
        project.status = Project.STATUS_UNDER_REVIEW
        project.admin_remarks = remarks or project.admin_remarks
        project.save(update_fields=['status', 'admin_remarks', 'updated_at'])
        log_audit(request.user, 'PROJECT_UNDER_REVIEW', f'Moved {project.project_id} to Under Review.', 'Project', project.id, request=request)
        messages.info(request, f'Project {project.project_id} marked Under Review.')

    return redirect('students:admin_student_profile', student_id=project.student.id)


@login_required
def project_github_update_view(request, project_id):
    """Section 19.A: Update GitHub repo URL, commit note, and optional GitHub API check."""
    project = get_object_or_404(Project, project_id=project_id)
    if not project.has_student_access(request.user):
        raise PermissionDenied('Access denied.')

    if request.method == 'POST':
        form = ProjectGitHubForm(request.POST)
        if form.is_valid():
            url = form.cleaned_data['github_repo_url'].strip()
            note = form.cleaned_data['github_last_commit_note'].strip()
            fetch_api = form.cleaned_data['fetch_from_github']

            project.github_repo_url = url
            project.github_last_commit_note = note
            if note:
                project.github_last_updated_at = timezone.now()

            if fetch_api and url and 'github.com/' in url:
                try:
                    parts = url.rstrip('/').split('github.com/')[-1].split('/')
                    if len(parts) >= 2:
                        owner, repo = parts[0], parts[1].replace('.git', '')
                        api_url = f'https://api.github.com/repos/{owner}/{repo}/commits?per_page=1'
                        req = urllib.request.Request(api_url, headers={'User-Agent': 'AcademicProjectTracker/1.0'})
                        with urllib.request.urlopen(req, timeout=5) as resp:
                            payload = json.loads(resp.read().decode('utf-8'))
                            if isinstance(payload, list) and payload:
                                commit_msg = payload[0]['commit']['message'].split('\n')[0][:250]
                                commit_date_str = payload[0]['commit']['author']['date']
                                project.github_last_commit_note = commit_msg
                                project.github_last_updated_at = timezone.datetime.fromisoformat(
                                    commit_date_str.replace('Z', '+00:00')
                                )
                                messages.success(request, 'Synced latest commit metadata from GitHub.')
                except Exception:
                    messages.warning(request, 'Saved GitHub URL. Live GitHub API lookup was unavailable (private repo or offline); manual update timestamp retained.')

            project.last_activity_at = timezone.now()
            project.save()
            log_audit(request.user, 'GITHUB_UPDATED', f'Updated GitHub activity for {project.project_id}.', 'Project', project.id, request=request)
            messages.success(request, 'GitHub repository details saved.')
    return redirect('projects:detail', project_id=project.project_id)


@login_required
def project_documents_view(request, project_id=None):
    """Section 15: Project Document Management with secure access and organized storage."""
    if project_id:
        project = get_object_or_404(Project, project_id=project_id)
        if not project.has_student_access(request.user):
            raise PermissionDenied('Access denied.')
    else:
        if request.user.is_staff_reviewer:
            project = Project.objects.order_by('-updated_at').first()
        else:
            student = request.user.student_profile
            project = Project.objects.filter(Q(student=student) | Q(team_members__student=student)).distinct().first()

    if not project:
        messages.info(request, 'Register a project first to manage project documents.')
        return redirect('projects:register' if request.user.is_student_user else 'projects:admin_tracker')

    form = ProjectDocumentForm(request.POST or None, request.FILES or None, project=project)
    if request.method == 'POST' and form.is_valid():
        doc = form.save(commit=False)
        doc.project = project
        doc.uploaded_by = request.user
        doc.save()
        project.last_activity_at = timezone.now()
        project.save(update_fields=['last_activity_at'])
        log_audit(
            request.user,
            'DOCUMENT_UPLOADED',
            f'Uploaded document "{doc.title}" ({doc.get_document_type_display()}) to {project.project_id}.',
            'ProjectDocument',
            doc.id,
            request=request,
        )
        messages.success(request, f'Document "{doc.title}" uploaded securely.')
        return redirect('projects:documents', project_id=project.project_id)

    documents = project.documents.select_related('phase', 'uploaded_by').order_by('-uploaded_at')
    return render(
        request,
        'projects/documents.html',
        {'project': project, 'documents': documents, 'form': form},
    )


@login_required
def protected_document_download_view(request, doc_id):
    """Serve documents only to authorized student owners, team members, or Admin."""
    doc = get_object_or_404(ProjectDocument.objects.select_related('project'), id=doc_id)
    if not doc.project.has_student_access(request.user):
        raise PermissionDenied('You are not authorized to access this document.')
    if not doc.file or not os.path.exists(doc.file.path):
        raise Http404('Document file not found.')
    inline = request.GET.get('inline') == '1'
    content_type, _ = mimetypes.guess_type(doc.file.path)
    resp = FileResponse(
        open(doc.file.path, 'rb'),
        as_attachment=not inline,
        filename=doc.original_filename or os.path.basename(doc.file.path),
        content_type=content_type or 'application/octet-stream',
    )
    return resp


@login_required
def student_portfolio_view(request, student_id=None):
    """Section 19.B: Student Project Portfolio page."""
    if student_id:
        student = get_object_or_404(StudentProfile.objects.select_related('user', 'academic_year', 'department'), id=student_id)
        if not request.user.is_staff_reviewer and (not hasattr(request.user, 'student_profile') or request.user.student_profile.id != student.id):
            raise PermissionDenied('You can only view your own portfolio.')
    else:
        if request.user.is_staff_reviewer:
            return redirect('projects:admin_tracker')
        student = request.user.student_profile

    projects = (
        Project.objects.filter(Q(student=student) | Q(team_members__student=student))
        .exclude(status__in=[Project.STATUS_DRAFT, Project.STATUS_REJECTED])
        .distinct()
        .prefetch_related('documents', 'phases')
        .order_by('-created_at')
    )
    screenshots = ProjectDocument.objects.filter(
        project__in=projects,
        document_type='SCREENSHOT',
    ).order_by('-uploaded_at')

    return render(
        request,
        'projects/portfolio.html',
        {'student': student, 'projects': projects, 'screenshots': screenshots},
    )


@login_required
def student_portfolio_pdf_view(request, student_id):
    """Export Student Project Portfolio as a clean PDF via ReportLab."""
    student = get_object_or_404(StudentProfile.objects.select_related('user', 'academic_year', 'department'), id=student_id)
    if not request.user.is_staff_reviewer and (not hasattr(request.user, 'student_profile') or request.user.student_profile.id != student.id):
        raise PermissionDenied('Access denied.')

    projects = (
        Project.objects.filter(Q(student=student) | Q(team_members__student=student))
        .exclude(status__in=[Project.STATUS_DRAFT, Project.STATUS_REJECTED])
        .distinct()
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    navy = colors.HexColor('#0F2942')
    royal = colors.HexColor('#1D4ED8')

    title_style = ParagraphStyle('SunTitle', parent=styles['Title'], textColor=navy, fontSize=20, spaceAfter=6)
    h2_style = ParagraphStyle('SunH2', parent=styles['Heading2'], textColor=royal, fontSize=13, spaceBefore=12, spaceAfter=4)

    story = [
        Paragraph('UNIVERSITY STUDENT PROJECT PORTFOLIO', title_style),
        Paragraph(f'<b>{student.full_name}</b> | Enrollment: {student.enrollment_number}', styles['Normal']),
        Paragraph(
            f'Department: {student.department.name} | {student.academic_year.name} (Sem {student.semester}) | Email: {student.user.email}',
            styles['Normal'],
        ),
        Spacer(1, 14),
    ]

    if student.bio:
        story.append(Paragraph('About Student', h2_style))
        story.append(Paragraph(student.bio, styles['Normal']))

    for proj in projects:
        story.append(Paragraph(f'{proj.project_id}: {proj.title}', h2_style))
        meta_table = Table(
            [
                ['Category', proj.category.name, 'Status', proj.get_status_display()],
                ['Domain', proj.domain, 'Overall Progress', f'{proj.overall_progress}%'],
                ['Tech Stack', proj.technology_stack, 'Mentor', proj.assigned_mentor.name if proj.assigned_mentor else 'Unassigned'],
            ],
            colWidths=[85, 175, 95, 165],
        )
        meta_table.setStyle(
            TableStyle([
                ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#EFF6FF')),
                ('BACKGROUND', (2, 0), (2, -1), colors.HexColor('#EFF6FF')),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
                ('FONTSIZE', (0, 0), (-1, -1), 8.5),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ])
        )
        story.append(meta_table)
        story.append(Spacer(1, 6))
        story.append(Paragraph(f'<b>Problem Statement:</b> {proj.problem_statement}', styles['Normal']))
        story.append(Paragraph(f'<b>Expected Outcome:</b> {proj.expected_outcome}', styles['Normal']))
        if proj.github_repo_url:
            story.append(Paragraph(f'<b>GitHub Repository:</b> {proj.github_repo_url}', styles['Normal']))
        story.append(Spacer(1, 10))

    if not projects.exists():
        story.append(Paragraph('No approved projects recorded in portfolio yet.', styles['Normal']))

    doc.build(story)
    buffer.seek(0)
    resp = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    resp['Content-Disposition'] = f'attachment; filename="portfolio_{student.enrollment_number}.pdf"'
    return resp


@login_required
def project_showcase_view(request):
    """Section 19.E: Dedicated Project Showcase displaying Admin-approved completed projects."""
    showcases = (
        ProjectShowcase.objects.filter(project__showcase_approved=True, project__status=Project.STATUS_COMPLETED)
        .select_related('project__student__academic_year', 'project__student__department', 'project__category')
        .order_by('-is_featured', '-approved_at')
    )
    year_id = request.GET.get('year')
    if year_id:
        showcases = showcases.filter(project__academic_year_id=year_id)

    return render(
        request,
        'projects/showcase.html',
        {
            'showcases': showcases,
            'academic_years': AcademicYear.objects.all(),
            'selected_year': year_id or '',
        },
    )


@admin_required
def admin_approve_showcase_view(request, project_id):
    """Admin approves a completed project for public Showcase display."""
    project = get_object_or_404(Project, project_id=project_id)
    existing = getattr(project, 'showcase', None)
    form = ProjectShowcaseForm(request.POST or None, request.FILES or None, instance=existing)
    if request.method == 'POST' and form.is_valid():
        sc = form.save(commit=False)
        sc.project = project
        sc.approved_by = request.user
        sc.save()
        project.showcase_approved = True
        project.save(update_fields=['showcase_approved'])
        log_audit(request.user, 'SHOWCASE_APPROVED', f'Approved {project.project_id} for Project Showcase.', 'Project', project.id, request=request)
        messages.success(request, f'{project.project_id} is now published on the Project Showcase.')
        return redirect('students:admin_student_profile', student_id=project.student.id)

    return render(request, 'projects/admin_showcase_form.html', {'project': project, 'form': form})


@admin_required
def admin_categories_view(request):
    """Section 18: Year-wise Project Categories management."""
    form = ProjectCategoryForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        cat = form.save()
        log_audit(request.user, 'CATEGORY_SAVED', f'Added project category {cat.name}.', 'ProjectCategory', cat.id, request=request)
        messages.success(request, f'Category "{cat.name}" saved.')
        return redirect('projects:admin_categories')

    categories = ProjectCategory.objects.select_related('academic_year').annotate(
        project_count=Count('projects')
    ).order_by('academic_year__year_number', 'name')
    return render(request, 'projects/admin_categories.html', {'categories': categories, 'form': form})


@admin_required
def admin_category_toggle_view(request, cat_id):
    if request.method == 'POST':
        cat = get_object_or_404(ProjectCategory, id=cat_id)
        cat.is_active = not cat.is_active
        cat.save(update_fields=['is_active'])
    return redirect('projects:admin_categories')


@staff_reviewer_required
def admin_project_tracker_view(request):
    """Section 4.C: STUDENT PROJECT TRACKER searchable, filterable, sortable, paginated table."""
    students_qs = StudentProfile.objects.select_related(
        'user', 'academic_year', 'department', 'section', 'assigned_mentor'
    ).prefetch_related('projects__phases', 'projects__assigned_mentor')

    q = request.GET.get('q', '').strip()
    year_id = request.GET.get('year', '').strip()
    dept_id = request.GET.get('department', '').strip()
    section_q = request.GET.get('section', '').strip()
    mentor_id = request.GET.get('mentor', '').strip()
    status_q = request.GET.get('status', '').strip()
    sort_by = request.GET.get('sort', 'enrollment')

    if q:
        students_qs = students_qs.filter(
            Q(full_name__icontains=q)
            | Q(enrollment_number__icontains=q)
            | Q(projects__title__icontains=q)
            | Q(projects__project_id__icontains=q)
        ).distinct()

    if year_id:
        students_qs = students_qs.filter(academic_year_id=year_id)
    if dept_id:
        students_qs = students_qs.filter(department_id=dept_id)
    if section_q:
        students_qs = students_qs.filter(section_label__iexact=section_q)
    if mentor_id:
        students_qs = students_qs.filter(Q(assigned_mentor_id=mentor_id) | Q(projects__assigned_mentor_id=mentor_id)).distinct()
    if status_q:
        if status_q == 'NO_PROJECT':
            students_qs = students_qs.filter(projects__isnull=True)
        else:
            students_qs = students_qs.filter(projects__status=status_q).distinct()

    # Build materialized rows with active project metadata so sorting by progress/deadline/last_update works cleanly
    rows = []
    for st in students_qs:
        proj = st.projects.order_by('-updated_at').first()
        rows.append({
            'student': st,
            'project': proj,
            'progress': float(proj.overall_progress) if proj else 0.0,
            'last_updated': proj.updated_at if proj else st.updated_at,
            'deadline': proj.expected_completion_date if (proj and proj.expected_completion_date) else timezone.localdate() + timedelta(days=3650),
            'has_deadline': bool(proj and proj.expected_completion_date),
        })

    if sort_by == 'progress_desc':
        rows.sort(key=lambda r: r['progress'], reverse=True)
    elif sort_by == 'progress_asc':
        rows.sort(key=lambda r: r['progress'])
    elif sort_by == 'updated_desc':
        rows.sort(key=lambda r: r['last_updated'], reverse=True)
    elif sort_by == 'deadline_asc':
        rows.sort(key=lambda r: r['deadline'])

    paginator = Paginator(rows, 15)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'projects/admin_tracker.html',
        {
            'page_obj': page_obj,
            'academic_years': AcademicYear.objects.all(),
            'departments': Department.objects.all(),
            'mentors': FacultyMentor.objects.filter(is_active=True),
            'status_choices': Project.STATUS_CHOICES,
            'filters': {
                'q': q,
                'year': year_id,
                'department': dept_id,
                'section': section_q,
                'mentor': mentor_id,
                'status': status_q,
                'sort': sort_by,
            },
        },
    )


@admin_required
def admin_project_comparison_view(request):
    """Section 19.C: Compare projects across academic years, departments, sections, and categories."""
    by_year = AcademicYear.objects.annotate(
        total_students=Count('students', distinct=True),
        total_projects=Count('projects', distinct=True),
        completed=Count('projects', filter=Q(projects__status=Project.STATUS_COMPLETED), distinct=True),
        avg_progress=Avg('projects__overall_progress'),
    ).order_by('year_number')

    by_dept = Department.objects.annotate(
        total_students=Count('students', distinct=True),
        total_projects=Count('students__projects', distinct=True),
        completed=Count('students__projects', filter=Q(students__projects__status=Project.STATUS_COMPLETED), distinct=True),
        avg_progress=Avg('students__projects__overall_progress'),
    ).order_by('name')

    by_category = ProjectCategory.objects.select_related('academic_year').annotate(
        total_projects=Count('projects', distinct=True),
        completed=Count('projects', filter=Q(projects__status=Project.STATUS_COMPLETED), distinct=True),
        avg_progress=Avg('projects__overall_progress'),
    ).filter(total_projects__gt=0).order_by('-total_projects')

    by_section = (
        StudentProfile.objects.values('academic_year__name', 'department__code', 'section_label')
        .annotate(
            student_count=Count('id', distinct=True),
            project_count=Count('projects', distinct=True),
            completed_count=Count('projects', filter=Q(projects__status=Project.STATUS_COMPLETED), distinct=True),
            avg_progress=Avg('projects__overall_progress'),
        )
        .order_by('academic_year__name', 'department__code', 'section_label')
    )

    return render(
        request,
        'projects/admin_comparison.html',
        {
            'by_year': by_year,
            'by_dept': by_dept,
            'by_category': by_category,
            'by_section': by_section,
        },
    )


@staff_reviewer_required
def admin_risk_monitor_view(request):
    """Section 14 & 19.D: Deadline & Delay Monitoring, Risk Identification, and Milestone Calendar."""
    today = timezone.localdate()
    projects = Project.objects.exclude(status=Project.STATUS_DRAFT).select_related(
        'student__user', 'student__academic_year', 'student__department', 'assigned_mentor'
    ).prefetch_related('phases', 'progress_updates', 'milestones', 'proposal_history')

    delayed_projects = []
    approaching_projects = []
    on_track_projects = []
    completed_projects = []
    at_risk_projects = []

    for p in projects:
        state = p.deadline_state
        flags = p.risk_flags()
        if state == 'Completed':
            completed_projects.append(p)
        elif state == 'Delayed':
            delayed_projects.append(p)
        elif state == 'Approaching Deadline':
            approaching_projects.append(p)
        else:
            on_track_projects.append(p)

        if flags:
            at_risk_projects.append({'project': p, 'flags': flags})

    upcoming_milestones = (
        Milestone.objects.filter(is_completed=False, target_date__gte=today - timedelta(days=30))
        .select_related('project__student')
        .order_by('target_date')[:30]
    )

    return render(
        request,
        'projects/admin_risk_monitor.html',
        {
            'delayed_projects': delayed_projects,
            'approaching_projects': approaching_projects,
            'on_track_count': len(on_track_projects),
            'completed_count': len(completed_projects),
            'at_risk_projects': at_risk_projects,
            'upcoming_milestones': upcoming_milestones,
        },
    )


@staff_reviewer_required
def admin_send_delay_reminder_view(request, project_id):
    """Send a deadline/delay reminder notification directly to a student."""
    if request.method == 'POST':
        project = get_object_or_404(Project, project_id=project_id)
        custom_msg = request.POST.get('message', '').strip()
        msg = custom_msg or (
            f'Reminder: Your project "{project.title}" ({project.project_id}) is delayed by {project.days_delayed} day(s). '
            'Please submit a progress update and complete pending milestones immediately.'
        )
        notify_user(
            project.student.user,
            title='Project Deadline Reminder',
            message=msg,
            category='DEADLINE',
            link_url=f'/progress/add/{project.project_id}/',
            sender=request.user,
            send_email_copy=True,
        )
        log_audit(
            request.user,
            'DEADLINE_REMINDER_SENT',
            f'Sent deadline reminder to {project.student.enrollment_number} for {project.project_id}.',
            'Project',
            project.id,
            request=request,
        )
        messages.success(request, f'Reminder sent to {project.student.full_name}.')
    return redirect(request.META.get('HTTP_REFERER', 'projects:admin_risk_monitor'))
