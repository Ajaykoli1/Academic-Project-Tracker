import io
import openpyxl
from django.contrib import messages
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import admin_required, faculty_required, staff_reviewer_required, student_required
from accounts.models import User
from audit.utils import log_audit
from evaluations.forms import ProjectEvaluationForm
from feedback.forms import FeedbackCreateForm
from feedback.models import Feedback
from notifications.models import notify_user
from projects.models import Project
from queries.models import StudentQuery
from tasks.forms import MilestoneForm, TaskForm
from tasks.models import Milestone, Task

from .forms import BulkStudentImportForm, FacultyMentorForm, StudentProfileUpdateForm
from .models import AcademicYear, Department, FacultyMentor, Section, StudentProfile


def _get_student_active_project(student_profile):
    """Return the student's primary/latest project (owned or team membership)."""
    owned = (
        Project.objects.filter(Q(student=student_profile) | Q(team_members__student=student_profile))
        .distinct()
        .select_related('category', 'academic_year', 'assigned_mentor')
        .order_by('-updated_at')
    )
    return owned.first(), owned


@student_required
def student_dashboard_view(request):
    """Personalized Student Dashboard with KPI cards, visual progress bar, and Chart.js datasets."""
    student = request.user.student_profile
    project, all_projects = _get_student_active_project(student)

    context = {
        'student': student,
        'project': project,
        'all_projects': all_projects,
        'completed_milestones': 0,
        'total_milestones': 0,
        'pending_tasks_count': 0,
        'feedback_count': 0,
        'unanswered_queries_count': 0,
        'days_remaining': None,
        'recent_updates': [],
        'upcoming_tasks': [],
        'recent_feedback': [],
    }

    if project:
        context['completed_milestones'] = project.milestones.filter(is_completed=True).count()
        context['total_milestones'] = project.milestones.count()
        context['pending_tasks_count'] = project.tasks.exclude(status=Task.STATUS_COMPLETED).count()
        context['feedback_count'] = project.feedbacks.count()
        context['days_remaining'] = project.days_remaining
        context['recent_updates'] = project.progress_updates.order_by('-update_date', '-created_at')[:5]
        context['upcoming_tasks'] = project.tasks.exclude(status=Task.STATUS_COMPLETED).order_by('due_date')[:5]
        context['recent_feedback'] = project.feedbacks.order_by('-created_at')[:4]

    context['unanswered_queries_count'] = StudentQuery.objects.filter(
        student=student,
        status__in=[StudentQuery.STATUS_OPEN, StudentQuery.STATUS_IN_PROGRESS],
    ).count()

    return render(request, 'students/dashboard.html', context)


@student_required
def student_profile_view(request):
    """View and edit student's own profile."""
    student = request.user.student_profile
    form = StudentProfileUpdateForm(request.POST or None, request.FILES or None, instance=student)
    if request.method == 'POST' and form.is_valid():
        profile = form.save()
        pic = form.cleaned_data.get('profile_picture')
        if pic:
            request.user.profile_picture = pic
        request.user.mobile_number = profile.mobile_number
        request.user.save(update_fields=['profile_picture', 'mobile_number'] if pic else ['mobile_number'])
        log_audit(request.user, 'PROFILE_UPDATED', 'Student updated personal profile.', 'StudentProfile', student.id, request=request)
        messages.success(request, 'Your profile has been updated.')
        return redirect('students:profile')

    return render(request, 'students/profile.html', {'student': student, 'form': form})


@faculty_required
def faculty_dashboard_view(request):
    """Faculty Dashboard for monitoring students' complete project progress and queries."""
    mentor_profile = getattr(request.user, 'faculty_profile', None)
    scope = request.GET.get('scope', 'all')
    today = timezone.localdate()

    projects_qs = Project.objects.exclude(status=Project.STATUS_DRAFT).select_related(
        'student__academic_year', 'student__department', 'assigned_mentor', 'category'
    )
    students_qs = StudentProfile.objects.select_related('user', 'academic_year', 'department', 'assigned_mentor')
    queries_qs = StudentQuery.objects.select_related('student', 'project')

    if scope == 'mine' and mentor_profile:
        projects_qs = projects_qs.filter(Q(assigned_mentor=mentor_profile) | Q(student__assigned_mentor=mentor_profile))
        students_qs = students_qs.filter(assigned_mentor=mentor_profile)
        queries_qs = queries_qs.filter(
            Q(student__assigned_mentor=mentor_profile) | Q(project__assigned_mentor=mentor_profile)
        )

    delayed_count = projects_qs.filter(expected_completion_date__lt=today).exclude(status=Project.STATUS_COMPLETED).count()
    stats = {
        'tracked_students': students_qs.count(),
        'total_projects': projects_qs.count(),
        'in_progress': projects_qs.filter(
            status__in=[Project.STATUS_PROPOSAL_APPROVED, Project.STATUS_IN_PROGRESS, Project.STATUS_UNDER_REVIEW]
        ).count(),
        'completed': projects_qs.filter(status=Project.STATUS_COMPLETED).count(),
        'delayed': delayed_count,
        'open_queries': queries_qs.filter(status__in=[StudentQuery.STATUS_OPEN, StudentQuery.STATUS_IN_PROGRESS]).count(),
        'pending_feedback': Feedback.objects.filter(
            status__in=[Feedback.STATUS_PENDING, Feedback.STATUS_CLARIFICATION]
        ).count(),
    }

    recent_updates = (
        projects_qs.order_by('-last_activity_at')[:8]
    )
    open_queries = queries_qs.filter(
        status__in=[StudentQuery.STATUS_OPEN, StudentQuery.STATUS_IN_PROGRESS]
    ).order_by('-created_at')[:8]

    return render(
        request,
        'students/faculty_dashboard.html',
        {
            'mentor_profile': mentor_profile,
            'scope': scope,
            'stats': stats,
            'recent_projects': recent_updates,
            'open_queries': open_queries,
        },
    )


@staff_reviewer_required
def admin_student_project_profile_view(request, student_id):
    """
    Section 5: Individual Student Project Profile.
    Comprehensive view of the student's entire project journey from registration to evaluation.
    """
    student = get_object_or_404(
        StudentProfile.objects.select_related('user', 'academic_year', 'department', 'section', 'assigned_mentor'),
        id=student_id,
    )
    projects = (
        Project.objects.filter(Q(student=student) | Q(team_members__student=student))
        .distinct()
        .select_related('category', 'academic_year', 'assigned_mentor')
        .order_by('-created_at')
    )
    selected_project_id = request.GET.get('project_id')
    if selected_project_id:
        project = projects.filter(id=selected_project_id).first() or projects.first()
    else:
        project = projects.first()

    mentors = FacultyMentor.objects.filter(is_active=True)
    feedback_form = FeedbackCreateForm()
    task_form = TaskForm()
    milestone_form = MilestoneForm()
    eval_form = None

    phases = []
    progress_updates = []
    progress_history = []
    pending_tasks = []
    completed_milestones = []
    all_milestones = []
    feedbacks = []
    queries = []
    documents = []
    proposal_history = []
    evaluation = None

    if project:
        phases = project.phases.prefetch_related('submissions').order_by('phase_number')
        progress_updates = project.progress_updates.select_related('phase', 'submitted_by', 'commented_by').order_by('-update_date', '-created_at')
        progress_history = project.progress_history.select_related('recorded_by').order_by('-created_at')[:25]
        pending_tasks = project.tasks.exclude(status=Task.STATUS_COMPLETED).order_by('due_date')
        all_milestones = project.milestones.order_by('target_date')
        completed_milestones = all_milestones.filter(is_completed=True)
        feedbacks = project.feedbacks.prefetch_related('replies').order_by('-created_at')
        documents = project.documents.select_related('phase', 'uploaded_by').order_by('-uploaded_at')
        proposal_history = project.proposal_history.select_related('acted_by').order_by('-created_at')
        evaluation = getattr(project, 'evaluation', None)
        eval_form = ProjectEvaluationForm(instance=evaluation)

    queries = StudentQuery.objects.filter(student=student).prefetch_related('messages').order_by('-updated_at')

    return render(
        request,
        'students/admin_student_project_profile.html',
        {
            'student': student,
            'projects': projects,
            'project': project,
            'mentors': mentors,
            'phases': phases,
            'progress_updates': progress_updates,
            'progress_history': progress_history,
            'pending_tasks': pending_tasks,
            'completed_milestones': completed_milestones,
            'all_milestones': all_milestones,
            'feedbacks': feedbacks,
            'queries': queries,
            'documents': documents,
            'proposal_history': proposal_history,
            'evaluation': evaluation,
            'feedback_form': feedback_form,
            'task_form': task_form,
            'milestone_form': milestone_form,
            'eval_form': eval_form,
        },
    )


@admin_required
def admin_assign_mentor_view(request, student_id):
    """Assign a faculty mentor to a student and their active projects."""
    if request.method != 'POST':
        return redirect('students:admin_student_profile', student_id=student_id)
    student = get_object_or_404(StudentProfile, id=student_id)
    mentor_id = request.POST.get('mentor_id')
    mentor = get_object_or_404(FacultyMentor, id=mentor_id) if mentor_id else None

    student.assigned_mentor = mentor
    student.save(update_fields=['assigned_mentor', 'updated_at'])
    Project.objects.filter(student=student).update(assigned_mentor=mentor)

    log_audit(
        request.user,
        'MENTOR_ASSIGNED',
        f'Assigned mentor {mentor.name if mentor else "None"} to {student.full_name}.',
        'StudentProfile',
        student.id,
        request=request,
    )
    if mentor:
        notify_user(
            student.user,
            title='Faculty Mentor Assigned',
            message=f'{mentor.name} ({mentor.designation}) has been assigned as your project mentor.',
            category='ACCOUNT',
            link_url='/student/dashboard/',
            sender=request.user,
        )
    messages.success(request, 'Faculty mentor updated successfully.')
    return redirect('students:admin_student_profile', student_id=student.id)


@admin_required
def admin_toggle_multiple_projects_view(request, student_id):
    if request.method == 'POST':
        student = get_object_or_404(StudentProfile, id=student_id)
        student.allow_multiple_projects = not student.allow_multiple_projects
        student.save(update_fields=['allow_multiple_projects'])
        log_audit(
            request.user,
            'TOGGLE_MULTIPLE_PROJECTS',
            f'Set allow_multiple_projects={student.allow_multiple_projects} for {student.enrollment_number}.',
            'StudentProfile',
            student.id,
            request=request,
        )
        messages.info(
            request,
            f'Multiple project permission set to {"Allowed" if student.allow_multiple_projects else "Single Project Only"} for {student.full_name}.',
        )
    return redirect('students:admin_student_profile', student_id=student_id)


@admin_required
def admin_mentors_view(request):
    """Section 19.F: Faculty Mentor Allocation & mentor-wise progress overview."""
    form = FacultyMentorForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        mentor = form.save()
        log_audit(request.user, 'MENTOR_CREATED', f'Added faculty mentor {mentor.name}.', 'FacultyMentor', mentor.id, request=request)
        messages.success(request, f'Mentor {mentor.name} added successfully.')
        return redirect('students:admin_mentors')

    mentors = FacultyMentor.objects.select_related('department').annotate(
        mentee_count=Count('mentees', distinct=True),
        project_count=Count('projects', distinct=True),
        avg_progress=Avg('projects__overall_progress'),
    ).order_by('name')

    return render(request, 'students/admin_mentors.html', {'mentors': mentors, 'form': form})


@admin_required
def admin_bulk_import_view(request):
    """Section 19.H: Bulk Student Import from Excel (.xlsx) with duplicate validation."""
    form = BulkStudentImportForm(request.POST or None, request.FILES or None)
    import_report = None

    if request.method == 'POST' and form.is_valid():
        wb = openpyxl.load_workbook(form.cleaned_data['excel_file'], data_only=True)
        ws = wb.active
        auto_approve = form.cleaned_data['auto_approve']

        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            messages.error(request, 'The uploaded Excel file is empty.')
            return redirect('students:admin_bulk_import')

        headers = [str(c).strip().lower() if c is not None else '' for c in rows[0]]
        required_cols = {'student_id', 'name', 'email', 'department', 'academic_year', 'section', 'semester'}
        col_index = {h: idx for idx, h in enumerate(headers)}
        missing = required_cols - set(col_index.keys())
        if missing:
            messages.error(request, f'Missing required columns: {", ".join(sorted(missing))}')
            return redirect('students:admin_bulk_import')

        created_count = 0
        skipped_rows = []
        approval_status = User.APPROVAL_APPROVED if auto_approve else User.APPROVAL_PENDING

        for row_num, row in enumerate(rows[1:], start=2):
            if not any(row):
                continue
            try:
                enr = str(row[col_index['student_id']] or '').strip().upper()
                name = str(row[col_index['name']] or '').strip()
                email = str(row[col_index['email']] or '').strip().lower()
                dept_val = str(row[col_index['department']] or '').strip()
                year_val = str(row[col_index['academic_year']] or '').strip()
                sec_val = str(row[col_index['section']] or 'A').strip().upper()
                sem_val = int(row[col_index['semester']] or 1)
                mobile = str(row[col_index['mobile']] or '9999999999').strip() if 'mobile' in col_index else '9999999999'
                batch = str(row[col_index['batch']] or '2024-2028').strip() if 'batch' in col_index else '2024-2028'

                if not enr or not name or not email:
                    skipped_rows.append((row_num, enr or '-', 'Missing Student ID, Name, or Email'))
                    continue

                if StudentProfile.objects.filter(enrollment_number__iexact=enr).exists() or User.objects.filter(
                    Q(username__iexact=enr) | Q(email__iexact=email)
                ).exists():
                    skipped_rows.append((row_num, enr, 'Duplicate Student ID or Email'))
                    continue

                dept = Department.objects.filter(Q(code__iexact=dept_val) | Q(name__iexact=dept_val)).first()
                if not dept:
                    dept = Department.objects.create(code=dept_val[:20].upper(), name=dept_val)

                ay = AcademicYear.objects.filter(
                    Q(name__iexact=year_val) | Q(code__iexact=year_val) | Q(year_number=int(year_val) if year_val.isdigit() else -1)
                ).first()
                if not ay:
                    skipped_rows.append((row_num, enr, f'Invalid Academic Year "{year_val}"'))
                    continue

                with transaction.atomic():
                    parts = name.split(' ', 1)
                    temp_password = User.objects.make_random_password(length=12) if hasattr(User.objects, 'make_random_password') else f'Sun@{enr}!'
                    user = User.objects.create_user(
                        username=enr,
                        email=email,
                        password=temp_password,
                        first_name=parts[0],
                        last_name=parts[1] if len(parts) > 1 else '',
                        role=User.ROLE_STUDENT,
                        approval_status=approval_status,
                        mobile_number=mobile,
                        approved_by=request.user if auto_approve else None,
                        approved_at=timezone.now() if auto_approve else None,
                    )
                    sec_obj, _ = Section.objects.get_or_create(name=sec_val, academic_year=ay, department=dept)
                    StudentProfile.objects.create(
                        user=user,
                        enrollment_number=enr,
                        full_name=name,
                        mobile_number=mobile,
                        academic_year=ay,
                        semester=max(1, min(8, sem_val)),
                        department=dept,
                        section=sec_obj,
                        section_label=sec_val,
                        batch=batch,
                    )
                created_count += 1
            except Exception as exc:
                skipped_rows.append((row_num, '-', str(exc)))

        log_audit(
            request.user,
            'BULK_STUDENT_IMPORT',
            f'Imported {created_count} students; skipped {len(skipped_rows)} rows.',
            'StudentProfile',
            '',
            request=request,
        )
        import_report = {'created_count': created_count, 'skipped_rows': skipped_rows}
        messages.success(request, f'Bulk import processed: {created_count} student(s) imported, {len(skipped_rows)} skipped.')

    return render(request, 'students/admin_bulk_import.html', {'form': form, 'import_report': import_report})


@admin_required
def admin_bulk_import_template_view(request):
    """Download sample Excel template for Bulk Student Import."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Students Import Template'
    ws.append(['student_id', 'name', 'email', 'department', 'academic_year', 'section', 'semester', 'mobile', 'batch'])
    ws.append(['STU2026CSE101', 'Aarav Sharma', 'aarav.sharma@university.edu', 'CSE', 'First Year', 'A', 2, '9876543210', '2026-2030'])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    resp = HttpResponse(
        buf.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    resp['Content-Disposition'] = 'attachment; filename="bulk_student_import_template.xlsx"'
    return resp
