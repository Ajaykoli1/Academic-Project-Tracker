import io
from datetime import timedelta
from decimal import Decimal
import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from evaluations.models import EvaluationAudit, ProjectEvaluation
from feedback.models import Feedback, FeedbackReply
from phases.models import PhaseSubmission, ProjectPhase
from progress.models import ProgressHistory, ProgressUpdate
from projects.models import Project, ProjectCategory, ProjectDocument, ProposalHistory
from queries.models import QueryMessage, StudentQuery
from students.models import AcademicYear, Department, FacultyMentor, StudentProfile


class AcademicTrackerWorkflowTests(TestCase):
    def setUp(self):
        self.ay = AcademicYear.objects.create(name='Third Year', year_number=3, code='TY')
        self.dept = Department.objects.create(name='Computer Science', code='CSE')
        self.cat = ProjectCategory.objects.create(academic_year=self.ay, name='Full Stack Development')
        self.mentor = FacultyMentor.objects.create(name='Dr. Mentor', email='mentor@university.edu', department=self.dept)

        self.admin_pw = 'AdminPass!2026'
        self.faculty_pw = 'FacultyPass!2026'
        self.student_pw = 'StudentPass!2026'

        self.admin = User.objects.create_superuser(
            username='sysadmin',
            email='sysadmin@university.edu',
            password=self.admin_pw,
            role=User.ROLE_ADMIN,
            approval_status=User.APPROVAL_APPROVED,
        )

        # Second student for isolation & security tests
        self.other_user = User.objects.create_user(
            username='STU2026CSE999',
            email='other@university.edu',
            password=self.student_pw,
            role=User.ROLE_STUDENT,
            approval_status=User.APPROVAL_APPROVED,
        )
        self.other_student = StudentProfile.objects.create(
            user=self.other_user,
            enrollment_number='STU2026CSE999',
            full_name='Other Student',
            mobile_number='9000000000',
            academic_year=self.ay,
            semester=5,
            department=self.dept,
            section_label='A',
            batch='2024-2028',
        )

    def test_complete_20_point_lifecycle_and_security(self):
        admin_client = Client()
        student_client = Client()
        other_client = Client()

        # 1. Admin can log in
        resp = admin_client.post(reverse('accounts:admin_login'), {'username': 'sysadmin', 'password': self.admin_pw})
        self.assertRedirects(resp, reverse('reports:admin_dashboard'))

        # 2. Student can register (+ duplicate validation)
        reg_payload = {
            'full_name': 'Riya Sen',
            'enrollment_number': 'STU2026CSE100',
            'email': 'riya.sen@university.edu',
            'mobile_number': '9876500001',
            'academic_year': self.ay.id,
            'semester': 5,
            'department': self.dept.id,
            'section': 'A',
            'batch': '2024-2028',
            'password': self.student_pw,
            'confirm_password': self.student_pw,
        }
        resp = student_client.post(reverse('accounts:register'), reg_payload)
        self.assertRedirects(resp, reverse('accounts:pending_approval'))
        riya_user = User.objects.get(username='STU2026CSE100')
        riya_profile = riya_user.student_profile

        # Duplicate check
        dup_client = Client()
        dup_resp = dup_client.post(reverse('accounts:register'), reg_payload)
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, 'already exists')

        # 3. Admin can approve a student
        resp = admin_client.post(reverse('accounts:approve_student', args=[riya_user.id]))
        self.assertEqual(resp.status_code, 302)
        riya_user.refresh_from_db()
        self.assertEqual(riya_user.approval_status, User.APPROVAL_APPROVED)

        # 4. Student can register a project (PRJ-YYYY-0001)
        today = timezone.localdate()
        proj_resp = student_client.post(
            reverse('projects:register'),
            {
                'title': 'Campus Smart Attendance',
                'category': self.cat.id,
                'academic_year': self.ay.id,
                'domain': 'EdTech',
                'problem_statement': 'Manual attendance wastes class time.',
                'description': 'QR + geolocation attendance platform.',
                'objectives': 'Automate attendance.',
                'proposed_solution': 'Django + Mobile QR.',
                'technology_stack': 'Python, Django, Bootstrap 5',
                'expected_outcome': '95% faster attendance.',
                'start_date': str(today - timedelta(days=30)),
                'expected_completion_date': str(today - timedelta(days=2)),
                'project_type': 'INDIVIDUAL',
                'submit_action': 'submit',
            },
        )
        project = Project.objects.get(student=riya_profile)
        self.assertTrue(project.project_id.startswith('PRJ-'))
        self.assertRedirects(proj_resp, reverse('projects:detail', args=[project.project_id]))
        self.assertEqual(project.status, Project.STATUS_PROPOSAL_PENDING)
        self.assertEqual(project.phases.count(), 10)

        # 5. Admin can approve proposal (unlocks Phase 2)
        resp = admin_client.post(
            reverse('projects:admin_proposal_action', args=[project.project_id]),
            {'decision': 'approve', 'remarks': 'Strong proposal'},
        )
        self.assertEqual(resp.status_code, 302)
        project.refresh_from_db()
        self.assertEqual(project.status, Project.STATUS_IN_PROGRESS)
        phase2 = project.phases.get(phase_number=2)
        phase3 = project.phases.get(phase_number=3)
        self.assertEqual(phase2.status, ProjectPhase.STATUS_NOT_STARTED)
        self.assertEqual(phase3.status, ProjectPhase.STATUS_LOCKED)

        # 6. Student submits Phase 2 details (and cannot submit locked Phase 3)
        student_client.post(
            reverse('phases:submit_phase', args=[phase2.id]),
            {'summary': 'Identified campus attendance problem', 'key_findings': 'Surveyed 120 students'},
        )
        phase2.refresh_from_db()
        self.assertEqual(phase2.status, ProjectPhase.STATUS_SUBMITTED)
        self.assertEqual(PhaseSubmission.objects.filter(phase=phase2).count(), 1)

        student_client.post(reverse('phases:submit_phase', args=[phase3.id]), {'summary': 'Bypass attempt'})
        phase3.refresh_from_db()
        self.assertEqual(phase3.status, ProjectPhase.STATUS_LOCKED)

        # 7. Admin requests changes then approves Phase 2
        admin_client.post(
            reverse('phases:admin_review_phase', args=[phase2.id]),
            {'action': 'modify', 'remarks': 'Add survey chart'},
        )
        phase2.refresh_from_db()
        self.assertEqual(phase2.status, ProjectPhase.STATUS_MODIFICATION_REQUESTED)

        admin_client.post(
            reverse('phases:admin_review_phase', args=[phase2.id]),
            {'action': 'approve', 'remarks': 'Great revision'},
        )
        phase2.refresh_from_db()
        phase3.refresh_from_db()
        self.assertEqual(phase2.status, ProjectPhase.STATUS_APPROVED)
        self.assertEqual(phase3.status, ProjectPhase.STATUS_NOT_STARTED)

        # 8. Student submits weekly progress & edits it while keeping ProgressHistory
        student_client.post(
            reverse('progress:add_progress', args=[project.project_id]),
            {
                'phase': phase3.id,
                'update_date': str(today),
                'progress_percentage': '35.00',
                'work_completed': 'Completed DB design',
                'work_in_progress': 'Building views',
                'next_week_plan': 'Add tests',
            },
        )
        upd = ProgressUpdate.objects.get(project=project)
        student_client.post(
            reverse('progress:edit_progress', args=[upd.id]),
            {
                'phase': phase3.id,
                'update_date': str(today),
                'progress_percentage': '45.00',
                'work_completed': 'Completed DB design and API',
                'work_in_progress': 'Building views',
                'next_week_plan': 'Add tests',
            },
        )
        self.assertEqual(ProgressHistory.objects.filter(project=project).count(), 2)

        # 9 & 10. Individual progress chart API & Admin dashboard chart API reflect real DB values
        chart_resp = student_client.get(reverse('reports:api_project_charts', args=[project.project_id]))
        self.assertEqual(chart_resp.status_code, 200)
        self.assertEqual(chart_resp.json()['progress_over_time']['data'], [45.0])

        admin_dash = admin_client.get(reverse('reports:admin_dashboard'))
        self.assertEqual(admin_dash.status_code, 200)
        admin_charts = admin_client.get(reverse('reports:api_admin_charts'))
        self.assertEqual(admin_charts.status_code, 200)
        self.assertGreaterEqual(admin_charts.json()['summary_kpis']['total_projects'], 1)

        # 11 & 12. Admin provides feedback, Student replies & marks addressed
        admin_client.post(
            reverse('feedback:create', args=[project.project_id]),
            {
                'category': 'DESIGN',
                'priority': 'HIGH',
                'description': 'Normalize attendance logs',
                'improvement_suggestions': 'Split session and scan tables',
            },
        )
        fb = Feedback.objects.get(project=project)
        student_client.post(
            reverse('feedback:detail', args=[fb.id]),
            {'action_taken': 'MARK_ADDRESSED', 'message': 'Normalized into two tables.'},
        )
        fb.refresh_from_db()
        self.assertEqual(fb.status, Feedback.STATUS_ADDRESSED)
        self.assertEqual(FeedbackReply.objects.filter(feedback=fb).count(), 1)

        # 13 & 14. Student raises query, Admin responds
        student_client.post(
            reverse('queries:create'),
            {
                'project': project.id,
                'subject': 'Need deployment advice',
                'category': 'TECHNICAL',
                'description': 'Can we deploy on Render?',
            },
        )
        qry = StudentQuery.objects.get(student=riya_profile)
        admin_client.post(
            reverse('queries:detail', args=[qry.query_id]),
            {'message': 'Yes, Render or Railway is approved.'},
        )
        qry.refresh_from_db()
        self.assertEqual(qry.status, StudentQuery.STATUS_ANSWERED)
        self.assertEqual(QueryMessage.objects.filter(query=qry).count(), 2)

        # 15. Admin tracks delayed projects
        delay_resp = admin_client.get(reverse('projects:admin_risk_monitor'))
        self.assertContains(delay_resp, project.project_id)

        # 16. Admin exports reports (Excel, PDF, CSV, and Individual Student PDF)
        self.assertEqual(admin_client.get(reverse('reports:export', args=['overall', 'xlsx'])).status_code, 200)
        self.assertEqual(admin_client.get(reverse('reports:export', args=['delayed', 'pdf'])).status_code, 200)
        self.assertEqual(admin_client.get(reverse('reports:export', args=['student_wise', 'csv'])).status_code, 200)
        self.assertEqual(admin_client.get(reverse('reports:individual_student_pdf', args=[riya_profile.id])).status_code, 200)

        # 17. Admin evaluates project (100 marks) with EvaluationAudit
        admin_client.post(
            reverse('evaluations:manage', args=[project.project_id]),
            {
                'problem_identification': '9',
                'creativity_innovation': '13',
                'technical_implementation': '22',
                'functionality_demo': '18',
                'documentation_github': '9',
                'presentation': '9',
                'individual_understanding': '9',
                'remarks': 'Strong implementation.',
                'is_published': 'on',
                'change_note': 'Panel grading',
            },
        )
        ev = ProjectEvaluation.objects.get(project=project)
        self.assertEqual(ev.total_marks, Decimal('89.00'))
        self.assertEqual(EvaluationAudit.objects.filter(evaluation=ev).count(), 1)

        # 18 & 19. Isolation & Document Security
        safe_pdf = SimpleUploadedFile('proposal.pdf', b'%PDF-1.4 test content', content_type='application/pdf')
        student_client.post(
            reverse('projects:documents', args=[project.project_id]),
            {'document_type': 'PROPOSAL_PDF', 'title': 'Proposal PDF', 'file': safe_pdf},
        )
        doc = ProjectDocument.objects.get(project=project)

        exe_file = SimpleUploadedFile('malware.exe', b'MZ', content_type='application/octet-stream')
        bad_doc_resp = student_client.post(
            reverse('projects:documents', args=[project.project_id]),
            {'document_type': 'OTHER', 'title': 'Bad', 'file': exe_file},
        )
        self.assertContains(bad_doc_resp, 'prohibited')
        self.assertEqual(ProjectDocument.objects.filter(project=project).count(), 1)

        other_client.post(reverse('accounts:login'), {'identifier': 'STU2026CSE999', 'password': self.student_pw})
        self.assertEqual(other_client.get(reverse('projects:detail', args=[project.project_id])).status_code, 403)
        self.assertEqual(other_client.get(reverse('projects:download_document', args=[doc.id])).status_code, 403)
        self.assertEqual(other_client.get(reverse('feedback:detail', args=[fb.id])).status_code, 403)
        self.assertEqual(other_client.get(reverse('queries:detail', args=[qry.query_id])).status_code, 403)
        self.assertEqual(other_client.get(reverse('projects:student_portfolio', args=[riya_profile.id])).status_code, 403)

        # 20. Historical records & audit logs remain intact
        self.assertGreaterEqual(ProposalHistory.objects.filter(project=project).count(), 2)
        self.assertGreaterEqual(AuditLog.objects.count(), 5)

        # Verify all primary Admin and Student pages render 200 OK
        for url in [
            reverse('students:dashboard'),
            reverse('students:profile'),
            reverse('projects:my_portfolio'),
            reverse('projects:student_portfolio_pdf', args=[riya_profile.id]),
            reverse('projects:showcase'),
            reverse('tasks:project_tasks', args=[project.project_id]),
            reverse('notifications:list'),
            reverse('evaluations:list'),
        ]:
            self.assertEqual(student_client.get(url).status_code, 200, f'Failed student URL: {url}')

        for url in [
            reverse('projects:admin_tracker'),
            reverse('projects:admin_categories'),
            reverse('projects:admin_comparison'),
            reverse('projects:admin_risk_monitor'),
            reverse('students:admin_student_profile', args=[riya_profile.id]),
            reverse('students:admin_mentors'),
            reverse('accounts:manage_faculty'),
            reverse('accounts:student_approvals'),
            reverse('students:admin_bulk_import'),
            reverse('feedback:list'),
            reverse('queries:list'),
            reverse('evaluations:list'),
            reverse('reports:hub'),
            reverse('notifications:admin_bulk'),
            reverse('audit:list'),
        ]:
            self.assertEqual(admin_client.get(url).status_code, 200, f'Failed admin URL: {url}')

    def test_faculty_role_creation_permissions_and_tracking(self):
        """Verify ONLY Admin can create Faculty accounts, and Faculty can track progress & queries but cannot access Admin-only tools."""
        admin_client = Client()
        faculty_client = Client()
        student_client = Client()

        admin_client.post(reverse('accounts:admin_login'), {'username': 'sysadmin', 'password': self.admin_pw})
        student_client.post(reverse('accounts:login'), {'identifier': 'STU2026CSE999', 'password': self.student_pw})

        # Student cannot access Admin Faculty creation page
        stu_resp = student_client.get(reverse('accounts:manage_faculty'))
        self.assertRedirects(stu_resp, reverse('students:dashboard'))

        # Admin creates a Faculty account
        create_resp = admin_client.post(
            reverse('accounts:manage_faculty'),
            {
                'full_name': 'Prof. Kavita Rao',
                'username': 'faculty_kavita',
                'email': 'kavita.rao@university.edu',
                'phone': '9876543211',
                'department': self.dept.id,
                'designation': 'Associate Professor',
                'specialization': 'Software Engineering',
                'password': self.faculty_pw,
                'confirm_password': self.faculty_pw,
            },
        )
        self.assertRedirects(create_resp, reverse('accounts:manage_faculty'))
        fac_user = User.objects.get(username='faculty_kavita')
        self.assertEqual(fac_user.role, User.ROLE_FACULTY)
        self.assertTrue(hasattr(fac_user, 'faculty_profile'))

        # Create a project and a student query for Faculty to track & answer
        today = timezone.localdate()
        proj = Project.objects.create(
            student=self.other_student,
            title='Faculty Tracked Project',
            category=self.cat,
            academic_year=self.ay,
            domain='Cloud',
            problem_statement='Tracking need',
            description='Desc',
            objectives='Obj',
            proposed_solution='Sol',
            technology_stack='Django',
            expected_outcome='Outcome',
            start_date=today - timedelta(days=10),
            expected_completion_date=today + timedelta(days=30),
            status=Project.STATUS_IN_PROGRESS,
        )
        upd = ProgressUpdate.objects.create(
            project=proj,
            submitted_by=self.other_user,
            update_date=today,
            progress_percentage=Decimal('40.00'),
            work_completed='Completed API skeleton',
            work_in_progress='Working on tests',
            next_week_plan='Deploy prototype',
        )
        qry = StudentQuery.objects.create(
            student=self.other_student,
            project=proj,
            subject='Query for Faculty',
            category='TECHNICAL',
            description='How should we structure migrations?',
        )
        QueryMessage.objects.create(query=qry, sender=self.other_user, message=qry.description)

        # Faculty logs in via dedicated Faculty Login portal
        f_login = faculty_client.post(
            reverse('accounts:faculty_login'),
            {'username': 'faculty_kavita', 'password': self.faculty_pw},
        )
        self.assertRedirects(f_login, reverse('students:faculty_dashboard'))

        # Faculty can view dashboard, tracker, student profile, progress updates, risks, and queries
        for url in [
            reverse('students:faculty_dashboard'),
            reverse('projects:admin_tracker'),
            reverse('students:admin_student_profile', args=[self.other_student.id]),
            reverse('progress:all_progress'),
            reverse('progress:project_progress', args=[proj.project_id]),
            reverse('projects:admin_risk_monitor'),
            reverse('queries:list'),
            reverse('queries:detail', args=[qry.query_id]),
            reverse('feedback:list'),
            reverse('tasks:list'),
            reverse('evaluations:list'),
            reverse('reports:individual_student_pdf', args=[self.other_student.id]),
        ]:
            self.assertEqual(faculty_client.get(url).status_code, 200, f'Failed faculty URL: {url}')

        # Faculty can comment on student progress & reply/resolve student query
        faculty_client.post(
            reverse('progress:admin_comment', args=[upd.id]),
            {'admin_comment': 'Good progress, keep committing tests.'},
        )
        upd.refresh_from_db()
        self.assertEqual(upd.admin_comment, 'Good progress, keep committing tests.')

        faculty_client.post(
            reverse('queries:detail', args=[qry.query_id]),
            {'message': 'Keep migrations incremental per app.', 'set_status': 'RESOLVED'},
        )
        qry.refresh_from_db()
        self.assertEqual(qry.status, StudentQuery.STATUS_RESOLVED)

        # Faculty CANNOT access Admin-only account creation, approvals, audit logs, bulk import, or categories
        for admin_only_url in [
            reverse('accounts:manage_faculty'),
            reverse('accounts:student_approvals'),
            reverse('students:admin_bulk_import'),
            reverse('projects:admin_categories'),
            reverse('notifications:admin_bulk'),
            reverse('audit:list'),
            reverse('reports:admin_dashboard'),
        ]:
            res = faculty_client.get(admin_only_url)
            self.assertRedirects(res, reverse('students:faculty_dashboard'))

    def test_bulk_student_import_and_login_lockout(self):
        admin_client = Client()
        admin_client.login(username='sysadmin', password=self.admin_pw)

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['student_id', 'name', 'email', 'department', 'academic_year', 'section', 'semester'])
        ws.append(['STU2026CSE501', 'Bulk Student', 'bulk501@university.edu', 'CSE', 'Third Year', 'A', 5])
        ws.append(['STU2026CSE999', 'Duplicate Student', 'other@university.edu', 'CSE', 'Third Year', 'A', 5])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)

        upload = SimpleUploadedFile('students.xlsx', buf.read(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp = admin_client.post(reverse('students:admin_bulk_import'), {'excel_file': upload, 'auto_approve': 'on'})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(StudentProfile.objects.filter(enrollment_number='STU2026CSE501').exists())

        # Login attempt lockout protection
        c = Client()
        for _ in range(5):
            c.post(reverse('accounts:login'), {'identifier': 'STU2026CSE999', 'password': 'WrongPassword1!'})
        locked_resp = c.post(reverse('accounts:login'), {'identifier': 'STU2026CSE999', 'password': self.student_pw})
        self.assertContains(locked_resp, 'temporarily locked')
