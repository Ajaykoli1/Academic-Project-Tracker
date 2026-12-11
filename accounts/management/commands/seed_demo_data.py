import os
import secrets
from datetime import timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import AdminProfile, User
from audit.models import AuditLog
from evaluations.models import EvaluationAudit, ProjectEvaluation
from feedback.models import Feedback, FeedbackReply
from notifications.models import Notification
from phases.models import PhaseSubmission, ProjectPhase, initialize_project_phases
from progress.models import ProgressHistory, ProgressUpdate
from projects.models import Project, ProjectCategory, ProjectShowcase, ProposalHistory
from queries.models import QueryMessage, StudentQuery
from students.models import AcademicYear, Department, FacultyMentor, Section, StudentProfile
from tasks.models import Milestone, Task


YEAR_CATEGORIES = {
    1: [
        'Basic Programming',
        'HTML/CSS/JavaScript',
        'Utility Applications',
        'Problem Identification',
        'Basic Websites',
    ],
    2: [
        'Python Applications',
        'Java Applications',
        'Database Management',
        'Web Development',
        'Mini Projects',
    ],
    3: [
        'Artificial Intelligence',
        'Machine Learning',
        'Full Stack Development',
        'Automation',
        'Data Analytics',
        'Industry-based Applications',
    ],
    4: [
        'Capstone Projects',
        'Industry-oriented Products',
        'Cloud Applications',
        'AI-based Products',
        'Advanced Full Stack Applications',
        'Deployable Solutions',
    ],
}


class Command(BaseCommand):
    help = 'Seed reference academic data and realistic demo records for Academic Project Tracker.'

    def add_arguments(self, parser):
        parser.add_argument('--with-demo-accounts', action='store_true', help='Also create demo admin, faculty, and student accounts')
        parser.add_argument('--demo-password', type=str, default='', help='Optional password for seeded demo accounts')

    def handle(self, *args, **options):
        with transaction.atomic():
            years = self._seed_years()
            depts = self._seed_departments()
            cats = self._seed_categories(years)

            if options['with_demo_accounts']:
                pw = options['demo_password'] or os.getenv('DEMO_ACCOUNT_PASSWORD') or secrets.token_urlsafe(10)
                admin_user = self._seed_demo_admin(pw)
                mentors = self._seed_mentors(depts, create_faculty_users=True, admin_user=admin_user, pw=pw)
                self._seed_demo_students_and_projects(years, depts, cats, mentors, admin_user, pw)
                self.stdout.write(self.style.SUCCESS(f'Demo accounts seeded (Admin, Faculty, Students). Temporary demo password: {pw}'))
            else:
                self._seed_mentors(depts, create_faculty_users=False)
                self.stdout.write(self.style.SUCCESS('Reference academic years, departments, categories, and mentors seeded.'))

    def _seed_years(self):
        defs = [
            (1, 'First Year', 'FY'),
            (2, 'Second Year', 'SY'),
            (3, 'Third Year', 'TY'),
            (4, 'Fourth Year', 'LY'),
        ]
        result = {}
        for num, name, code in defs:
            obj, _ = AcademicYear.objects.get_or_create(
                year_number=num,
                defaults={'name': name, 'code': code, 'is_active': True},
            )
            result[num] = obj
        return result

    def _seed_departments(self):
        defs = [
            ('CSE', 'Computer Science & Engineering'),
            ('AI-ML', 'Artificial Intelligence & Machine Learning'),
            ('DS', 'Data Science'),
            ('BCA', 'Bachelor of Computer Applications'),
            ('MCA', 'Master of Computer Applications'),
        ]
        result = {}
        for code, name in defs:
            obj, _ = Department.objects.get_or_create(code=code, defaults={'name': name, 'is_active': True})
            result[code] = obj
        return result

    def _seed_categories(self, years):
        result = {}
        for y_num, names in YEAR_CATEGORIES.items():
            ay = years[y_num]
            result[y_num] = []
            for cname in names:
                cat, _ = ProjectCategory.objects.get_or_create(
                    academic_year=ay,
                    name=cname,
                    defaults={'description': f'{ay.name} category: {cname}', 'is_active': True},
                )
                result[y_num].append(cat)
        return result

    def _seed_mentors(self, depts, create_faculty_users=False, admin_user=None, pw=None):
        mentor_defs = [
            ('faculty_ananya', 'Dr. Ananya Verma', 'ananya.verma@university.edu', depts['CSE'], 'Associate Professor', 'Full Stack & Cloud'),
            ('faculty_rohan', 'Prof. Rohan Kulkarni', 'rohan.kulkarni@university.edu', depts['AI-ML'], 'Assistant Professor', 'Machine Learning & NLP'),
            ('faculty_meera', 'Dr. Meera Nair', 'meera.nair@university.edu', depts['DS'], 'Professor', 'Data Analytics & Databases'),
            ('faculty_vikram', 'Prof. Vikram Joshi', 'vikram.joshi@university.edu', depts['BCA'], 'Assistant Professor', 'Web & Python Engineering'),
        ]
        mentors = []
        for uname, name, email, dept, desig, spec in mentor_defs:
            faculty_user = None
            if create_faculty_users and pw:
                parts = name.split(' ', 1)
                faculty_user, f_created = User.objects.get_or_create(
                    username=uname,
                    defaults={
                        'email': email,
                        'first_name': parts[0],
                        'last_name': parts[1] if len(parts) > 1 else '',
                        'role': User.ROLE_FACULTY,
                        'approval_status': User.APPROVAL_APPROVED,
                        'mobile_number': '9811001122',
                        'approved_by': admin_user,
                        'approved_at': timezone.now(),
                    },
                )
                if f_created:
                    faculty_user.set_password(pw)
                    faculty_user.save()

            m, created = FacultyMentor.objects.get_or_create(
                email=email,
                defaults={
                    'user': faculty_user,
                    'name': name,
                    'department': dept,
                    'designation': desig,
                    'specialization': spec,
                    'phone': '9811001122',
                },
            )
            if not created and faculty_user and not m.user:
                m.user = faculty_user
                m.save(update_fields=['user'])
            mentors.append(m)
        return mentors

    def _seed_demo_admin(self, pw):
        admin_user, created = User.objects.get_or_create(
            username='admin_coordinator',
            defaults={
                'email': 'coordinator@university.edu',
                'first_name': 'Academic',
                'last_name': 'Coordinator',
                'role': User.ROLE_ADMIN,
                'approval_status': User.APPROVAL_APPROVED,
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created:
            admin_user.set_password(pw)
            admin_user.save()
        AdminProfile.objects.get_or_create(
            user=admin_user,
            defaults={'employee_id': 'EMP-ACA-001', 'designation': 'Head Project Coordinator', 'department': 'CSE'},
        )
        return admin_user

    def _seed_demo_students_and_projects(self, years, depts, cats, mentors, admin_user, pw):
        today = timezone.localdate()
        student_specs = [
            ('STU2026CSE001', 'Aarav Sharma', 'aarav.sharma@university.edu', 3, 5, 'CSE', 'A', '2024-2028', mentors[0], User.APPROVAL_APPROVED, 'IN_PROGRESS', -10, 45),
            ('STU2026AIML002', 'Priya Patel', 'priya.patel@university.edu', 4, 7, 'AI-ML', 'A', '2023-2027', mentors[1], User.APPROVAL_APPROVED, 'COMPLETED', -100, -5),
            ('STU2026DS003', 'Kabir Verma', 'kabir.verma@university.edu', 2, 3, 'DS', 'B', '2025-2029', mentors[2], User.APPROVAL_APPROVED, 'IN_PROGRESS', -60, -10),
            ('STU2026BCA004', 'Sneha Reddy', 'sneha.reddy@university.edu', 1, 2, 'BCA', 'A', '2026-2029', mentors[3], User.APPROVAL_APPROVED, 'PROPOSAL_PENDING', 0, 60),
            ('STU2026CSE005', 'Devansh Gupta', 'devansh.gupta@university.edu', 3, 6, 'CSE', 'B', '2024-2028', mentors[0], User.APPROVAL_APPROVED, 'UNDER_REVIEW', -50, 20),
            ('STU2026CSE006', 'Anjali Nair', 'anjali.nair@university.edu', 1, 1, 'CSE', 'A', '2026-2030', mentors[3], User.APPROVAL_PENDING, None, 0, 0),
        ]

        project_titles = {
            'STU2026CSE001': ('Smart Campus Energy Optimizer', 'Smart Campus', 'Python, Django, Bootstrap 5, Chart.js', cats[3][2]),
            'STU2026AIML002': ('AI-Driven Clinical Triage Assistant', 'Healthcare AI', 'Python, FastAPI, PyTorch, PostgreSQL', cats[4][3]),
            'STU2026DS003': ('Student Placement Analytics Engine', 'EdTech Analytics', 'Python, Pandas, Django, Chart.js', cats[2][2]),
            'STU2026BCA004': ('Campus Lost & Found Portal', 'Community Utility', 'HTML5, CSS3, JavaScript, Bootstrap', cats[1][4]),
            'STU2026CSE005': ('Automated Exam Proctoring Dashboard', 'EdTech Security', 'Python, OpenCV, Django, WebRTC', cats[3][3]),
        }

        for enr, name, email, y_num, sem, d_code, sec_lbl, batch, mentor, app_status, p_status, start_off, end_off in student_specs:
            parts = name.split(' ', 1)
            user, u_created = User.objects.get_or_create(
                username=enr,
                defaults={
                    'email': email,
                    'first_name': parts[0],
                    'last_name': parts[1] if len(parts) > 1 else '',
                    'role': User.ROLE_STUDENT,
                    'approval_status': app_status,
                    'mobile_number': '9876543210',
                    'approved_by': admin_user if app_status == User.APPROVAL_APPROVED else None,
                    'approved_at': timezone.now() if app_status == User.APPROVAL_APPROVED else None,
                },
            )
            if u_created:
                user.set_password(pw)
                user.save()

            sec_obj, _ = Section.objects.get_or_create(name=sec_lbl, academic_year=years[y_num], department=depts[d_code])
            sp, _ = StudentProfile.objects.get_or_create(
                user=user,
                defaults={
                    'enrollment_number': enr,
                    'full_name': name,
                    'mobile_number': '9876543210',
                    'academic_year': years[y_num],
                    'semester': sem,
                    'department': depts[d_code],
                    'section': sec_obj,
                    'section_label': sec_lbl,
                    'batch': batch,
                    'assigned_mentor': mentor,
                },
            )

            if not p_status or enr not in project_titles:
                continue
            title, domain, stack, cat = project_titles[enr]
            if Project.objects.filter(student=sp).exists():
                continue

            proj = Project.objects.create(
                student=sp,
                title=title,
                category=cat,
                academic_year=years[y_num],
                domain=domain,
                problem_statement=f'Addressing real-world institutional bottlenecks in {domain.lower()} through automation and analytics.',
                description=f'{title} provides a full-lifecycle solution designed for university project tracking.',
                objectives='1. Eliminate manual tracking.\n2. Provide real-time insights.\n3. Ensure high reliability.',
                proposed_solution='Modular web platform built with clean relational data architecture and interactive dashboards.',
                technology_stack=stack,
                expected_outcome='Measurable efficiency improvement and production-ready deployment.',
                start_date=today + timedelta(days=start_off),
                expected_completion_date=today + timedelta(days=end_off),
                actual_completion_date=(today + timedelta(days=end_off)) if p_status == Project.STATUS_COMPLETED else None,
                assigned_mentor=mentor,
                status=p_status,
                github_repo_url=f'https://github.com/campus-projects/{enr.lower()}',
                github_last_updated_at=timezone.now() - timedelta(days=2),
                github_last_commit_note='Implemented core API endpoints and unit tests',
            )

            ProposalHistory.objects.create(
                project=proj,
                version=1,
                action='SUBMITTED',
                remarks='Initial proposal submission.',
                acted_by=user,
            )

            approved_prop = p_status != Project.STATUS_PROPOSAL_PENDING
            initialize_project_phases(proj, proposal_approved=approved_prop)

            if approved_prop:
                ProposalHistory.objects.create(
                    project=proj,
                    version=2,
                    action='APPROVED',
                    remarks='Approved by coordinator.',
                    acted_by=admin_user,
                )

            if p_status == Project.STATUS_COMPLETED:
                for ph in proj.phases.all():
                    ph.status = ProjectPhase.STATUS_APPROVED
                    ph.actual_completion_date = today - timedelta(days=5)
                    ph.approved_by = admin_user
                    ph.approved_at = timezone.now()
                    ph.save()
                proj.showcase_approved = True
                proj.save(update_fields=['showcase_approved'])
                ProjectShowcase.objects.get_or_create(
                    project=proj,
                    defaults={
                        'tagline': 'AI-assisted patient triage and priority routing',
                        'highlight_summary': proj.description,
                        'demo_link': 'https://demo.university.edu/triage',
                        'approved_by': admin_user,
                    },
                )
                ev = ProjectEvaluation.objects.create(
                    project=proj,
                    evaluated_by=admin_user,
                    problem_identification=Decimal('9.5'),
                    creativity_innovation=Decimal('14.0'),
                    technical_implementation=Decimal('23.0'),
                    functionality_demo=Decimal('18.5'),
                    documentation_github=Decimal('9.0'),
                    presentation=Decimal('9.0'),
                    individual_understanding=Decimal('9.5'),
                    remarks='Exemplary capstone implementation and clean architecture.',
                    is_published=True,
                )
                EvaluationAudit.objects.create(
                    evaluation=ev,
                    changed_by=admin_user,
                    previous_scores={},
                    new_scores=ev.scores_dict(),
                    new_total=ev.total_marks,
                    change_note='Initial final panel evaluation',
                )

            elif p_status == Project.STATUS_IN_PROGRESS:
                for ph_num in (1, 2, 3):
                    ph = proj.phases.filter(phase_number=ph_num).first()
                    if ph:
                        ph.status = ProjectPhase.STATUS_APPROVED
                        ph.actual_completion_date = today - timedelta(days=14 - ph_num * 3)
                        ph.approved_by = admin_user
                        ph.approved_at = timezone.now()
                        ph.save()
                p4 = proj.phases.filter(phase_number=4).first()
                if p4:
                    p4.status = ProjectPhase.STATUS_IN_PROGRESS
                    p4.save()
                    PhaseSubmission.objects.create(
                        phase=p4,
                        submitted_by=user,
                        version=1,
                        summary='Submitted ER diagram and system architecture draft.',
                        status=PhaseSubmission.STATUS_SUBMITTED,
                    )

            if approved_prop:
                weeks = [15, 30, 45, 60] if p_status != Project.STATUS_COMPLETED else [20, 45, 75, 100]
                for idx, pct in enumerate(weeks):
                    upd_date = today - timedelta(days=(len(weeks) - idx) * 7)
                    upd = ProgressUpdate.objects.create(
                        project=proj,
                        phase=proj.current_phase,
                        submitted_by=user,
                        update_date=upd_date,
                        progress_percentage=Decimal(str(pct)),
                        work_completed=f'Week {idx + 1} milestone deliverables and module integration completed.',
                        work_in_progress='Refining UI and adding automated validation tests.',
                        challenges_faced='Optimizing query latency on large datasets.',
                        next_week_plan='Complete next phase review items and documentation.',
                        github_commit_url=f'https://github.com/campus-projects/{enr.lower()}/commit/wk{idx+1}',
                    )
                    ProgressHistory.objects.create(
                        progress_update=upd,
                        project=proj,
                        recorded_by=user,
                        event_type=ProgressHistory.EVENT_CREATED,
                        previous_percentage=Decimal(str(weeks[idx - 1])) if idx > 0 else None,
                        new_percentage=Decimal(str(pct)),
                        snapshot={'progress_percentage': pct, 'update_date': str(upd_date)},
                    )

                Task.objects.create(
                    project=proj,
                    assigned_to=sp,
                    created_by=admin_user,
                    title='Finalize ER Diagram & Schema',
                    description='Complete normalized database schema and submit in Phase 4.',
                    start_date=today - timedelta(days=10),
                    due_date=today - timedelta(days=2),
                    priority='HIGH',
                    status=Task.STATUS_COMPLETED if p_status == Project.STATUS_COMPLETED else Task.STATUS_OVERDUE if proj.is_delayed else Task.STATUS_IN_PROGRESS,
                    completion_date=today - timedelta(days=3) if p_status == Project.STATUS_COMPLETED else None,
                )
                Task.objects.create(
                    project=proj,
                    assigned_to=sp,
                    created_by=user,
                    title='Write Unit & Integration Tests',
                    description='Ensure core endpoints have automated test coverage.',
                    start_date=today,
                    due_date=today + timedelta(days=10),
                    priority='MEDIUM',
                    status=Task.STATUS_COMPLETED if p_status == Project.STATUS_COMPLETED else Task.STATUS_PENDING,
                )
                Milestone.objects.create(
                    project=proj,
                    title='Proposal Approval',
                    target_date=today - timedelta(days=15),
                    is_mandatory=True,
                    is_completed=True,
                    completed_at=timezone.now() - timedelta(days=15),
                    created_by=admin_user,
                )
                Milestone.objects.create(
                    project=proj,
                    title='Prototype Demonstration',
                    target_date=today + timedelta(days=14),
                    is_mandatory=True,
                    is_completed=(p_status == Project.STATUS_COMPLETED),
                    completed_at=timezone.now() if p_status == Project.STATUS_COMPLETED else None,
                    created_by=admin_user,
                )

                fb = Feedback.objects.create(
                    project=proj,
                    student=sp,
                    given_by=admin_user,
                    category='DESIGN',
                    description='Ensure database indexes are added on frequently queried enrollment and status fields.',
                    improvement_suggestions='Add composite indexes and document API payloads.',
                    priority='MEDIUM',
                    response_deadline=today + timedelta(days=5),
                    status=Feedback.STATUS_RESOLVED if p_status == Project.STATUS_COMPLETED else Feedback.STATUS_PENDING,
                )
                FeedbackReply.objects.create(
                    feedback=fb,
                    author=user,
                    message='Acknowledged! Adding indexes in next migration.',
                    action_taken='REPLY',
                )

                qry = StudentQuery.objects.create(
                    student=sp,
                    project=proj,
                    subject='Clarification on Phase 4 ER Diagram format',
                    category='SUBMISSION',
                    description='Should we upload the ER diagram as PNG or PDF inside Phase 4?',
                    status=StudentQuery.STATUS_ANSWERED if enr == 'STU2026CSE001' else StudentQuery.STATUS_OPEN,
                )
                QueryMessage.objects.create(query=qry, sender=user, message=qry.description)
                if enr == 'STU2026CSE001':
                    QueryMessage.objects.create(query=qry, sender=admin_user, message='Both PNG and PDF formats are accepted in the Document Vault.')

            proj.recalculate_progress()
            Notification.objects.create(
                recipient=user,
                sender=admin_user,
                title='Welcome to Academic Project Tracker',
                message=f'Your project {proj.project_id} ({proj.title}) is active in the system.',
                category='GENERAL',
                link_url=f'/projects/{proj.project_id}/',
            )
            AuditLog.objects.create(
                user=user,
                action='DEMO_SEED_PROJECT',
                target_model='Project',
                target_id=str(proj.id),
                description=f'Seeded project {proj.project_id} for {sp.enrollment_number}.',
            )
