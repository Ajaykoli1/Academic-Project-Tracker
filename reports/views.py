import io
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncMonth
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.decorators import admin_required, staff_reviewer_required
from accounts.models import User
from audit.utils import log_audit
from phases.models import ProjectPhase, STANDARD_PHASES
from projects.models import Project
from queries.models import StudentQuery
from students.models import AcademicYear, Department, StudentProfile
from tasks.models import Task

from .exports import (
    REPORT_DEFINITIONS,
    build_report_data,
    export_csv_response,
    export_excel_response,
    export_pdf_response,
)


def _apply_dashboard_filters(projects_qs, students_qs, queries_qs, params):
    year_id = params.get('year', '').strip()
    semester = params.get('semester', '').strip()
    dept_id = params.get('department', '').strip()
    section = params.get('section', '').strip()
    status = params.get('status', '').strip()
    date_from = params.get('date_from', '').strip()
    date_to = params.get('date_to', '').strip()

    if year_id:
        projects_qs = projects_qs.filter(academic_year_id=year_id)
        students_qs = students_qs.filter(academic_year_id=year_id)
        queries_qs = queries_qs.filter(student__academic_year_id=year_id)
    if semester:
        projects_qs = projects_qs.filter(student__semester=semester)
        students_qs = students_qs.filter(semester=semester)
        queries_qs = queries_qs.filter(student__semester=semester)
    if dept_id:
        projects_qs = projects_qs.filter(student__department_id=dept_id)
        students_qs = students_qs.filter(department_id=dept_id)
        queries_qs = queries_qs.filter(student__department_id=dept_id)
    if section:
        projects_qs = projects_qs.filter(student__section_label__iexact=section)
        students_qs = students_qs.filter(section_label__iexact=section)
        queries_qs = queries_qs.filter(student__section_label__iexact=section)
    if status:
        projects_qs = projects_qs.filter(status=status)
    if date_from:
        projects_qs = projects_qs.filter(created_at__date__gte=date_from)
        queries_qs = queries_qs.filter(created_at__date__gte=date_from)
    if date_to:
        projects_qs = projects_qs.filter(created_at__date__lte=date_to)
        queries_qs = queries_qs.filter(created_at__date__lte=date_to)

    return projects_qs, students_qs, queries_qs


@admin_required
def admin_dashboard_view(request):
    """Section 4: Main Admin Dashboard with 10 dynamic DB overview cards and 6 interactive Chart.js graphs."""
    today = timezone.localdate()
    projects_qs, students_qs, queries_qs = _apply_dashboard_filters(
        Project.objects.all(),
        StudentProfile.objects.select_related('user'),
        StudentQuery.objects.all(),
        request.GET,
    )

    registered_projects = projects_qs.exclude(status=Project.STATUS_DRAFT)
    delayed_count = projects_qs.filter(
        expected_completion_date__lt=today
    ).exclude(status=Project.STATUS_COMPLETED).count()

    not_started_count = projects_qs.filter(
        status__in=[Project.STATUS_NOT_STARTED, Project.STATUS_DRAFT]
    ).count()

    stats = {
        'total_students': students_qs.count(),
        'approved_students': students_qs.filter(user__approval_status=User.APPROVAL_APPROVED).count(),
        'total_projects': registered_projects.count(),
        'pending_proposals': projects_qs.filter(status=Project.STATUS_PROPOSAL_PENDING).count(),
        'in_progress': projects_qs.filter(
            status__in=[Project.STATUS_PROPOSAL_APPROVED, Project.STATUS_IN_PROGRESS, Project.STATUS_UNDER_REVIEW]
        ).count(),
        'completed': projects_qs.filter(status=Project.STATUS_COMPLETED).count(),
        'delayed': delayed_count,
        'not_started': not_started_count,
        'total_queries': queries_qs.count(),
        'unanswered_queries': queries_qs.filter(
            status__in=[StudentQuery.STATUS_OPEN, StudentQuery.STATUS_IN_PROGRESS]
        ).count(),
    }

    recent_projects = projects_qs.select_related('student', 'academic_year', 'assigned_mentor').order_by('-updated_at')[:6]
    pending_students = StudentProfile.objects.select_related('user', 'academic_year', 'department').filter(
        user__approval_status=User.APPROVAL_PENDING
    ).order_by('-created_at')[:5]
    recent_queries = queries_qs.select_related('student').order_by('-created_at')[:5]

    return render(
        request,
        'admin_panel/dashboard.html',
        {
            'stats': stats,
            'academic_years': AcademicYear.objects.all(),
            'departments': Department.objects.all(),
            'status_choices': Project.STATUS_CHOICES,
            'semesters': range(1, 9),
            'recent_projects': recent_projects,
            'pending_students': pending_students,
            'recent_queries': recent_queries,
            'filters': {
                'year': request.GET.get('year', ''),
                'semester': request.GET.get('semester', ''),
                'department': request.GET.get('department', ''),
                'section': request.GET.get('section', ''),
                'status': request.GET.get('status', ''),
                'date_from': request.GET.get('date_from', ''),
                'date_to': request.GET.get('date_to', ''),
            },
        },
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_admin_dashboard_charts(request):
    """DRF endpoint returning real-time filtered datasets for Dashboard Chart.js graphs."""
    if not request.user.is_staff_reviewer:
        return Response({'detail': 'Admin or Faculty access required.'}, status=403)

    today = timezone.localdate()
    projects_qs, students_qs, _ = _apply_dashboard_filters(
        Project.objects.all(),
        StudentProfile.objects.all(),
        StudentQuery.objects.all(),
        request.GET,
    )

    # 1. Project Status Distribution
    status_keys = [
        (Project.STATUS_NOT_STARTED, 'Not Started'),
        (Project.STATUS_PROPOSAL_PENDING, 'Proposal Pending'),
        (Project.STATUS_PROPOSAL_APPROVED, 'Proposal Approved'),
        (Project.STATUS_IN_PROGRESS, 'In Progress'),
        (Project.STATUS_UNDER_REVIEW, 'Under Review'),
        (Project.STATUS_COMPLETED, 'Completed'),
        (Project.STATUS_ON_HOLD, 'On Hold'),
        (Project.STATUS_REJECTED, 'Rejected'),
    ]
    status_dist = {
        'labels': [label for _, label in status_keys],
        'data': [projects_qs.filter(status=key).count() for key, _ in status_keys],
    }

    # 2. Year-wise Project Progress
    years = AcademicYear.objects.order_by('year_number')
    year_labels = []
    year_students = []
    year_registered = []
    year_completed = []
    year_in_progress = []
    for ay in years:
        year_labels.append(ay.name)
        year_students.append(students_qs.filter(academic_year=ay).count())
        ay_proj = projects_qs.filter(academic_year=ay)
        year_registered.append(ay_proj.exclude(status=Project.STATUS_DRAFT).count())
        year_completed.append(ay_proj.filter(status=Project.STATUS_COMPLETED).count())
        year_in_progress.append(
            ay_proj.filter(status__in=[Project.STATUS_IN_PROGRESS, Project.STATUS_PROPOSAL_APPROVED, Project.STATUS_UNDER_REVIEW]).count()
        )
    year_wise = {
        'labels': year_labels,
        'students': year_students,
        'registered': year_registered,
        'completed': year_completed,
        'in_progress': year_in_progress,
    }

    # 3. Monthly Project Completion
    comp_qs = (
        projects_qs.filter(status=Project.STATUS_COMPLETED)
        .annotate(month=TruncMonth('actual_completion_date'))
        .values('month')
        .annotate(total=Count('id'))
        .order_by('month')
    )
    monthly_labels = []
    monthly_counts = []
    for item in comp_qs:
        if item['month']:
            monthly_labels.append(item['month'].strftime('%b %Y'))
            monthly_counts.append(item['total'])
    if not monthly_labels:
        monthly_labels = [today.strftime('%b %Y')]
        monthly_counts = [0]

    # 4. Project Phase Completion (% of projects that approved each phase)
    total_projects_for_phase = projects_qs.exclude(status=Project.STATUS_DRAFT).count() or 1
    phase_labels = []
    phase_pcts = []
    for num, name, _, _ in STANDARD_PHASES:
        approved_cnt = ProjectPhase.objects.filter(
            project__in=projects_qs,
            phase_number=num,
            status=ProjectPhase.STATUS_APPROVED,
        ).count()
        phase_labels.append(f'P{num}: {name}')
        phase_pcts.append(round((approved_cnt / total_projects_for_phase) * 100, 1))

    # 5. Student Performance Distribution (using real progress, review history & deadlines)
    perf_counts = {
        'Excellent Progress': 0,
        'Good Progress': 0,
        'Average Progress': 0,
        'Needs Attention': 0,
    }
    for p in projects_qs.prefetch_related('phases', 'proposal_history'):
        band = p.performance_band()
        perf_counts[band] = perf_counts.get(band, 0) + 1

    # 6. Department-wise Project Statistics
    dept_labels = []
    dept_registered = []
    dept_completion_rate = []
    for dept in Department.objects.order_by('code'):
        d_proj = projects_qs.filter(student__department=dept).exclude(status=Project.STATUS_DRAFT)
        cnt = d_proj.count()
        comp_cnt = d_proj.filter(status=Project.STATUS_COMPLETED).count()
        dept_labels.append(dept.code)
        dept_registered.append(cnt)
        dept_completion_rate.append(round((comp_cnt / cnt) * 100, 1) if cnt else 0)

    # Also return filtered summary KPIs so cards update live if requested via AJAX
    delayed_count = projects_qs.filter(expected_completion_date__lt=today).exclude(status=Project.STATUS_COMPLETED).count()
    return Response({
        'status_distribution': status_dist,
        'year_wise': year_wise,
        'monthly_completion': {'labels': monthly_labels, 'data': monthly_counts},
        'phase_completion': {'labels': phase_labels, 'data': phase_pcts},
        'performance_distribution': {
            'labels': list(perf_counts.keys()),
            'data': list(perf_counts.values()),
        },
        'department_stats': {
            'labels': dept_labels,
            'registered': dept_registered,
            'completion_rate': dept_completion_rate,
        },
        'summary_kpis': {
            'total_students': students_qs.count(),
            'total_projects': projects_qs.exclude(status=Project.STATUS_DRAFT).count(),
            'completed': projects_qs.filter(status=Project.STATUS_COMPLETED).count(),
            'delayed': delayed_count,
        },
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_project_charts(request, project_id):
    """DRF JSON endpoint for Student Dashboard & Individual Student Project Profile charts."""
    project = get_object_or_404(Project, project_id=project_id)
    if not project.has_student_access(request.user):
        return Response({'detail': 'Permission denied.'}, status=403)

    updates = list(project.progress_updates.order_by('update_date', 'created_at'))
    progress_labels = [f'Wk {i + 1} ({u.update_date.strftime("%d %b")})' for i, u in enumerate(updates)]
    progress_values = [float(u.progress_percentage) for u in updates]

    # Weekly increment / velocity chart
    weekly_deltas = []
    prev = 0.0
    for val in progress_values:
        weekly_deltas.append(round(max(0.0, val - prev), 1))
        prev = val

    # Phase-wise completion
    phase_status_map = {
        ProjectPhase.STATUS_APPROVED: 100,
        ProjectPhase.STATUS_SUBMITTED: 80,
        ProjectPhase.STATUS_MODIFICATION_REQUESTED: 60,
        ProjectPhase.STATUS_IN_PROGRESS: 45,
        ProjectPhase.STATUS_REJECTED: 25,
        ProjectPhase.STATUS_NOT_STARTED: 10,
        ProjectPhase.STATUS_LOCKED: 0,
    }
    phases = project.phases.order_by('phase_number')
    phase_labels = [f'P{ph.phase_number}: {ph.name[:14]}' for ph in phases]
    phase_values = [phase_status_map.get(ph.status, 0) for ph in phases]

    # Task completion
    today = timezone.localdate()
    Task.objects.filter(project=project, status__in=[Task.STATUS_PENDING, Task.STATUS_IN_PROGRESS], due_date__lt=today).update(status=Task.STATUS_OVERDUE)
    tasks_qs = project.tasks.all()
    task_counts = [
        tasks_qs.filter(status=Task.STATUS_COMPLETED).count(),
        tasks_qs.filter(status=Task.STATUS_IN_PROGRESS).count(),
        tasks_qs.filter(status=Task.STATUS_PENDING).count(),
        tasks_qs.filter(status=Task.STATUS_OVERDUE).count(),
    ]

    return Response({
        'progress_over_time': {'labels': progress_labels, 'data': progress_values},
        'weekly_velocity': {'labels': progress_labels, 'data': weekly_deltas},
        'phase_completion': {'labels': phase_labels, 'data': phase_values},
        'task_completion': {
            'labels': ['Completed', 'In Progress', 'Pending', 'Overdue'],
            'data': task_counts,
        },
    })


@admin_required
def reports_hub_view(request):
    """Section 16: Reports & Export Hub supporting 10 institutional reports in Excel, PDF, CSV."""
    filters = {
        'year': request.GET.get('year', '').strip(),
        'department': request.GET.get('department', '').strip(),
        'status': request.GET.get('status', '').strip(),
        'date_from': request.GET.get('date_from', '').strip(),
        'date_to': request.GET.get('date_to', '').strip(),
    }
    preview_key = request.GET.get('preview', 'overall')
    title, headers, rows = build_report_data(preview_key, filters)

    return render(
        request,
        'reports/reports_hub.html',
        {
            'report_definitions': REPORT_DEFINITIONS,
            'academic_years': AcademicYear.objects.all(),
            'departments': Department.objects.all(),
            'status_choices': Project.STATUS_CHOICES,
            'filters': filters,
            'preview_key': preview_key,
            'preview_title': title,
            'preview_headers': headers,
            'preview_rows': rows[:25],
            'total_row_count': len(rows),
        },
    )


@admin_required
def export_report_view(request, report_key, fmt):
    """Export any of the 10 reports in xlsx, pdf, or csv."""
    filters = {
        'year': request.GET.get('year', '').strip(),
        'department': request.GET.get('department', '').strip(),
        'status': request.GET.get('status', '').strip(),
        'date_from': request.GET.get('date_from', '').strip(),
        'date_to': request.GET.get('date_to', '').strip(),
    }
    title, headers, rows = build_report_data(report_key, filters)
    filename = f'project_{report_key}_report_{timezone.localdate()}'

    log_audit(
        request.user,
        'REPORT_EXPORTED',
        f'Exported {title} as {fmt.upper()} ({len(rows)} rows).',
        'Report',
        report_key,
        request=request,
    )

    if fmt == 'xlsx':
        return export_excel_response(title, headers, rows, filename)
    if fmt == 'csv':
        return export_csv_response(headers, rows, filename)
    if fmt == 'pdf':
        return export_pdf_response(title, headers, rows, filename)
    return redirect('reports:hub')


@staff_reviewer_required
def export_individual_student_report_pdf(request, student_id):
    """Generate a comprehensive Individual Student Project Report PDF."""
    student = get_object_or_404(
        StudentProfile.objects.select_related('user', 'academic_year', 'department', 'assigned_mentor'),
        id=student_id,
    )
    project = student.projects.order_by('-updated_at').first()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=32, leftMargin=32, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    navy = colors.HexColor('#0F2942')
    royal = colors.HexColor('#1D4ED8')

    h1 = ParagraphStyle('H1', parent=styles['Title'], textColor=navy, fontSize=18, spaceAfter=4)
    h2 = ParagraphStyle('H2', parent=styles['Heading2'], textColor=royal, fontSize=12, spaceBefore=10, spaceAfter=4)
    small = ParagraphStyle('Small', parent=styles['Normal'], fontSize=8.5, leading=11)

    story = [
        Paragraph('ACADEMIC PROJECT TRACKER — STUDENT PROJECT REPORT', h1),
        Paragraph(f'Generated: {timezone.localtime().strftime("%Y-%m-%d %H:%M")}', small),
        Spacer(1, 10),
        Paragraph('1. Student Information', h2),
    ]

    st_table = Table([
        ['Student Name', student.full_name, 'Enrollment No.', student.enrollment_number],
        ['Email', student.user.email, 'Mobile', student.mobile_number],
        ['Department', student.department.name, 'Academic Year', f'{student.academic_year.name} (Sem {student.semester})'],
        ['Section / Batch', f'{student.display_section} / {student.batch}', 'Faculty Mentor', student.assigned_mentor.name if student.assigned_mentor else 'Unassigned'],
    ], colWidths=[85, 180, 85, 180])
    st_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#EFF6FF')),
        ('BACKGROUND', (2, 0), (2, -1), colors.HexColor('#EFF6FF')),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
    ]))
    story.append(st_table)

    if project:
        story.append(Paragraph('2. Project Details & Final Status', h2))
        pr_table = Table([
            ['Project ID', project.project_id, 'Status', project.get_status_display()],
            ['Title', project.title, 'Overall Progress', f'{project.overall_progress}%'],
            ['Category', project.category.name, 'Domain', project.domain],
            ['Start Date', str(project.start_date or '-'), 'Expected Completion', str(project.expected_completion_date or '-')],
            ['Tech Stack', project.technology_stack, 'GitHub', project.github_repo_url or '-'],
        ], colWidths=[85, 180, 95, 170])
        pr_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#EFF6FF')),
            ('BACKGROUND', (2, 0), (2, -1), colors.HexColor('#EFF6FF')),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ]))
        story.append(pr_table)
        story.append(Spacer(1, 6))
        story.append(Paragraph(f'<b>Problem Statement:</b> {project.problem_statement}', small))

        story.append(Paragraph('3. Project Phases', h2))
        ph_rows = [['#', 'Phase Name', 'Status', 'Target Date', 'Completed Date']]
        for ph in project.phases.order_by('phase_number'):
            ph_rows.append([str(ph.phase_number), ph.name, ph.get_status_display(), str(ph.target_completion_date or '-'), str(ph.actual_completion_date or '-')])
        ph_tbl = Table(ph_rows, colWidths=[25, 170, 130, 100, 105])
        ph_tbl.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), navy),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CBD5E1')),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
        ]))
        story.append(ph_tbl)

        story.append(Paragraph('4. Progress History', h2))
        upd_rows = [['Date', 'Progress %', 'Work Completed']]
        for u in project.progress_updates.order_by('update_date')[:15]:
            upd_rows.append([str(u.update_date), f'{u.progress_percentage}%', Paragraph(u.work_completed[:180], small)])
        if len(upd_rows) == 1:
            upd_rows.append(['-', '-', 'No progress updates recorded yet.'])
        upd_tbl = Table(upd_rows, colWidths=[80, 70, 380])
        upd_tbl.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), navy),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CBD5E1')),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
        ]))
        story.append(upd_tbl)

        story.append(Paragraph('5. Milestones & Feedback Summary', h2))
        for ms in project.milestones.order_by('target_date'):
            state = 'Completed' if ms.is_completed else 'Pending'
            story.append(Paragraph(f'• Milestone: <b>{ms.title}</b> (Target: {ms.target_date}) — {state}', small))
        for fb in project.feedbacks.order_by('-created_at')[:10]:
            story.append(Paragraph(f'• Feedback ({fb.get_category_display()} | {fb.get_priority_display()}): {fb.description} [{fb.get_status_display()}]', small))

        ev = getattr(project, 'evaluation', None)
        story.append(Paragraph('6. Evaluation Marks', h2))
        if ev:
            ev_tbl = Table([
                ['Problem (10)', 'Innovation (15)', 'Technical (25)', 'Demo (20)', 'Docs (10)', 'Pres (10)', 'Und (10)', 'Total (100)'],
                [
                    str(ev.problem_identification),
                    str(ev.creativity_innovation),
                    str(ev.technical_implementation),
                    str(ev.functionality_demo),
                    str(ev.documentation_github),
                    str(ev.presentation),
                    str(ev.individual_understanding),
                    f'{ev.total_marks} ({ev.grade})',
                ],
            ], colWidths=[62, 68, 65, 58, 56, 56, 56, 109])
            ev_tbl.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), navy),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CBD5E1')),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
            ]))
            story.append(ev_tbl)
            if ev.remarks:
                story.append(Spacer(1, 4))
                story.append(Paragraph(f'<b>Evaluator Remarks:</b> {ev.remarks}', small))
        else:
            story.append(Paragraph('Project has not been evaluated yet.', small))
    else:
        story.append(Paragraph('Student has not registered a project yet.', small))

    doc.build(story)
    buf.seek(0)
    log_audit(request.user, 'INDIVIDUAL_REPORT_PDF', f'Exported individual report PDF for {student.enrollment_number}.', 'StudentProfile', student.id, request=request)
    resp = HttpResponse(buf.getvalue(), content_type='application/pdf')
    resp['Content-Disposition'] = f'attachment; filename="student_report_{student.enrollment_number}.pdf"'
    return resp
