import csv
import io
from django.db.models import Avg, Count, Q
from django.http import HttpResponse
from django.utils import timezone
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from evaluations.models import ProjectEvaluation
from projects.models import Project
from queries.models import StudentQuery
from students.models import AcademicYear, FacultyMentor, StudentProfile


REPORT_DEFINITIONS = [
    ('overall', 'Overall Project Progress Report', 'Complete status, phase, and progress summary of all projects.'),
    ('year_wise', 'Year-wise Project Report', 'Comparison of students, registrations, completions, and average progress by academic year.'),
    ('student_wise', 'Student-wise Project Report', 'Detailed per-student enrollment, mentor, project status, and progress breakdown.'),
    ('mentor_wise', 'Faculty Mentor-wise Report', 'Mentor workload, assigned students, projects, and completion metrics.'),
    ('completed', 'Completed Projects Report', 'Archive of verified completed projects, tech stacks, and completion dates.'),
    ('delayed', 'Delayed Projects Report', 'Projects past their expected completion date with days delayed.'),
    ('pending_proposal', 'Pending Proposal Report', 'Proposals awaiting Administrator review or modification resubmission.'),
    ('evaluation', 'Project Evaluation Report', '100-mark rubric breakdown, grades, and publication status.'),
    ('participation', 'Student Participation Report', 'Student registration, approval status, and project participation coverage.'),
    ('query_resolution', 'Query Resolution Report', 'Student queries, response status, and resolution timestamps.'),
]


def _filtered_projects(filters):
    qs = Project.objects.select_related(
        'student__user',
        'student__academic_year',
        'student__department',
        'category',
        'assigned_mentor',
    ).prefetch_related('phases')
    if filters.get('year'):
        qs = qs.filter(academic_year_id=filters['year'])
    if filters.get('department'):
        qs = qs.filter(student__department_id=filters['department'])
    if filters.get('status'):
        qs = qs.filter(status=filters['status'])
    if filters.get('date_from'):
        qs = qs.filter(created_at__date__gte=filters['date_from'])
    if filters.get('date_to'):
        qs = qs.filter(created_at__date__lte=filters['date_to'])
    return qs


def build_report_data(report_key, filters):
    """Return (title, headers, rows) for any of the 10 standard reports."""
    projects = _filtered_projects(filters)
    students = StudentProfile.objects.select_related('user', 'academic_year', 'department', 'assigned_mentor')
    if filters.get('year'):
        students = students.filter(academic_year_id=filters['year'])
    if filters.get('department'):
        students = students.filter(department_id=filters['department'])

    if report_key == 'overall':
        headers = ['Project ID', 'Title', 'Student', 'Enrollment', 'Year', 'Dept', 'Phase', 'Progress %', 'Status', 'Deadline']
        rows = [
            [
                p.project_id,
                p.title,
                p.student.full_name,
                p.student.enrollment_number,
                p.academic_year.name,
                p.student.department.code,
                f'P{p.current_phase.phase_number}: {p.current_phase.name}' if p.current_phase else '-',
                f'{p.overall_progress}%',
                p.get_status_display(),
                str(p.expected_completion_date or '-'),
            ]
            for p in projects
        ]
        return 'Overall Project Progress Report', headers, rows

    if report_key == 'year_wise':
        headers = ['Academic Year', 'Total Students', 'Registered Projects', 'In Progress', 'Completed', 'Avg Progress %']
        rows = []
        for ay in AcademicYear.objects.order_by('year_number'):
            ay_p = projects.filter(academic_year=ay)
            ay_s = students.filter(academic_year=ay).count()
            avg_p = ay_p.aggregate(a=Avg('overall_progress'))['a'] or 0
            rows.append([
                ay.name,
                ay_s,
                ay_p.count(),
                ay_p.filter(status__in=[Project.STATUS_IN_PROGRESS, Project.STATUS_PROPOSAL_APPROVED, Project.STATUS_UNDER_REVIEW]).count(),
                ay_p.filter(status=Project.STATUS_COMPLETED).count(),
                f'{round(float(avg_p), 2)}%',
            ])
        return 'Year-wise Project Report', headers, rows

    if report_key == 'student_wise':
        headers = ['Enrollment', 'Student Name', 'Year', 'Dept', 'Section', 'Mentor', 'Project ID', 'Project Title', 'Progress %', 'Status']
        rows = []
        for st in students.prefetch_related('projects'):
            p = st.projects.order_by('-updated_at').first()
            rows.append([
                st.enrollment_number,
                st.full_name,
                st.academic_year.name,
                st.department.code,
                st.display_section,
                st.assigned_mentor.name if st.assigned_mentor else 'Unassigned',
                p.project_id if p else 'Not Registered',
                p.title if p else '-',
                f'{p.overall_progress}%' if p else '0%',
                p.get_status_display() if p else 'No Project',
            ])
        return 'Student-wise Project Report', headers, rows

    if report_key == 'mentor_wise':
        headers = ['Mentor Name', 'Email', 'Department', 'Assigned Students', 'Active Projects', 'Completed Projects', 'Avg Progress %']
        rows = []
        for m in FacultyMentor.objects.select_related('department').annotate(
            s_count=Count('mentees', distinct=True),
            p_count=Count('projects', distinct=True),
            c_count=Count('projects', filter=Q(projects__status=Project.STATUS_COMPLETED), distinct=True),
            avg_p=Avg('projects__overall_progress'),
        ):
            rows.append([
                m.name,
                m.email,
                m.department.code if m.department else 'General',
                m.s_count,
                m.p_count,
                m.c_count,
                f'{round(float(m.avg_p or 0), 2)}%',
            ])
        return 'Faculty Mentor-wise Report', headers, rows

    if report_key == 'completed':
        comp = projects.filter(status=Project.STATUS_COMPLETED)
        headers = ['Project ID', 'Title', 'Student', 'Enrollment', 'Year', 'Dept', 'Tech Stack', 'Completion Date', 'Showcase']
        rows = [
            [
                p.project_id,
                p.title,
                p.student.full_name,
                p.student.enrollment_number,
                p.academic_year.name,
                p.student.department.code,
                p.technology_stack,
                str(p.actual_completion_date or p.updated_at.date()),
                'Yes' if p.showcase_approved else 'No',
            ]
            for p in comp
        ]
        return 'Completed Projects Report', headers, rows

    if report_key == 'delayed':
        today = timezone.localdate()
        delayed = [p for p in projects if p.is_delayed]
        headers = ['Project ID', 'Title', 'Student', 'Enrollment', 'Current Phase', 'Progress %', 'Deadline', 'Days Delayed']
        rows = [
            [
                p.project_id,
                p.title,
                p.student.full_name,
                p.student.enrollment_number,
                p.current_phase.name if p.current_phase else '-',
                f'{p.overall_progress}%',
                str(p.expected_completion_date),
                p.days_delayed,
            ]
            for p in delayed
        ]
        return 'Delayed Projects Report', headers, rows

    if report_key == 'pending_proposal':
        pend = projects.filter(status__in=[Project.STATUS_PROPOSAL_PENDING, Project.STATUS_MODIFICATION_REQUESTED])
        headers = ['Project ID', 'Title', 'Student', 'Enrollment', 'Year', 'Category', 'Status', 'Submitted On']
        rows = [
            [
                p.project_id,
                p.title,
                p.student.full_name,
                p.student.enrollment_number,
                p.academic_year.name,
                p.category.name,
                p.get_status_display(),
                p.created_at.strftime('%Y-%m-%d'),
            ]
            for p in pend
        ]
        return 'Pending Proposal Report', headers, rows

    if report_key == 'evaluation':
        evals = ProjectEvaluation.objects.select_related('project__student__academic_year', 'project__student__department')
        if filters.get('year'):
            evals = evals.filter(project__academic_year_id=filters['year'])
        if filters.get('department'):
            evals = evals.filter(project__student__department_id=filters['department'])
        headers = ['Project ID', 'Project Title', 'Student', 'Problem(10)', 'Innovation(15)', 'Tech(25)', 'Demo(20)', 'Docs(10)', 'Pres(10)', 'Und(10)', 'Total(100)', 'Grade', 'Published']
        rows = [
            [
                e.project.project_id,
                e.project.title,
                e.project.student.full_name,
                float(e.problem_identification),
                float(e.creativity_innovation),
                float(e.technical_implementation),
                float(e.functionality_demo),
                float(e.documentation_github),
                float(e.presentation),
                float(e.individual_understanding),
                float(e.total_marks),
                e.grade,
                'Yes' if e.is_published else 'No',
            ]
            for e in evals
        ]
        return 'Project Evaluation Report', headers, rows

    if report_key == 'participation':
        headers = ['Enrollment', 'Name', 'Email', 'Year', 'Dept', 'Batch', 'Account Status', 'Projects Count']
        rows = [
            [
                st.enrollment_number,
                st.full_name,
                st.user.email,
                st.academic_year.name,
                st.department.code,
                st.batch,
                st.user.get_approval_status_display(),
                st.projects.count(),
            ]
            for st in students.prefetch_related('projects')
        ]
        return 'Student Participation Report', headers, rows

    if report_key == 'query_resolution':
        queries = StudentQuery.objects.select_related('student', 'project')
        if filters.get('year'):
            queries = queries.filter(student__academic_year_id=filters['year'])
        if filters.get('department'):
            queries = queries.filter(student__department_id=filters['department'])
        headers = ['Query ID', 'Student', 'Enrollment', 'Project ID', 'Category', 'Subject', 'Status', 'Raised On', 'Resolved On']
        rows = [
            [
                q.query_id,
                q.student.full_name,
                q.student.enrollment_number,
                q.project.project_id if q.project else '-',
                q.get_category_display(),
                q.subject,
                q.get_status_display(),
                q.created_at.strftime('%Y-%m-%d %H:%M'),
                q.resolved_at.strftime('%Y-%m-%d %H:%M') if q.resolved_at else '-',
            ]
            for q in queries
        ]
        return 'Query Resolution Report', headers, rows

    return 'Project Report', [], []


def export_excel_response(title, headers, rows, filename):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:31]

    # Title banner
    ws.append([f'ACADEMIC PROJECT TRACKER - {title}'])
    ws.append([f'Generated on: {timezone.localtime().strftime("%Y-%m-%d %H:%M")}'])
    ws.append([])
    ws.append(headers)

    header_fill = PatternFill(start_color='0F2942', end_color='0F2942', fill_type='solid')
    header_font = Font(color='FFFFFF', bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=4, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')

    for r in rows:
        ws.append(list(r))

    for col in ws.columns:
        max_len = max((len(str(c.value or '')) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 3, 12), 45)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    resp = HttpResponse(
        buf.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    resp['Content-Disposition'] = f'attachment; filename="{filename}.xlsx"'
    return resp


def export_csv_response(headers, rows, filename):
    resp = HttpResponse(content_type='text/csv')
    resp['Content-Disposition'] = f'attachment; filename="{filename}.csv"'
    writer = csv.writer(resp)
    writer.writerow(headers)
    for r in rows:
        writer.writerow(r)
    return resp


def export_pdf_response(title, headers, rows, filename):
    buf = io.BytesIO()
    page = landscape(A4) if len(headers) > 7 else A4
    doc = SimpleDocTemplate(buf, pagesize=page, rightMargin=24, leftMargin=24, topMargin=28, bottomMargin=28)
    styles = getSampleStyleSheet()
    navy = colors.HexColor('#0F2942')

    title_style = ParagraphStyle('RepTitle', parent=styles['Title'], textColor=navy, fontSize=16, spaceAfter=4)
    cell_style = ParagraphStyle('Cell', parent=styles['Normal'], fontSize=7.5, leading=9.5)
    head_style = ParagraphStyle('Head', parent=styles['Normal'], fontSize=8, textColor=colors.white, leading=10)

    story = [
        Paragraph(f'ACADEMIC PROJECT TRACKER — {title}', title_style),
        Paragraph(f'One Student, One Project | Generated: {timezone.localtime().strftime("%Y-%m-%d %H:%M")}', styles['Normal']),
        Spacer(1, 10),
    ]

    table_data = [[Paragraph(f'<b>{h}</b>', head_style) for h in headers]]
    for r in rows:
        table_data.append([Paragraph(str(val), cell_style) for val in r])

    if not rows:
        table_data.append([Paragraph('No matching records found.', cell_style)] + [''] * (len(headers) - 1))

    avail_width = page[0] - 48
    col_w = avail_width / max(len(headers), 1)
    table = Table(table_data, colWidths=[col_w] * len(headers), repeatRows=1)
    table.setStyle(
        TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), navy),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
            ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CBD5E1')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ])
    )
    story.append(table)
    doc.build(story)
    buf.seek(0)
    resp = HttpResponse(buf.getvalue(), content_type='application/pdf')
    resp['Content-Disposition'] = f'attachment; filename="{filename}.pdf"'
    return resp
