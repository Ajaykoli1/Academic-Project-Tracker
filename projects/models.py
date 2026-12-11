import os
from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from .validators import validate_safe_document, validate_safe_image


def project_document_upload_path(instance, filename):
    """Organized storage: Academic Year / Student ID / Project ID / Phase."""
    year_slug = instance.project.academic_year.code if instance.project and instance.project.academic_year else 'GEN'
    student_id = instance.project.student.enrollment_number if instance.project and instance.project.student else 'UNK'
    project_id = instance.project.project_id if instance.project else 'DRAFT'
    phase_slug = f'phase_{instance.phase.phase_number}' if instance.phase else 'general'
    safe_name = os.path.basename(filename).replace(' ', '_')
    return f'documents/{year_slug}/{student_id}/{project_id}/{phase_slug}/{safe_name}'


class ProjectCategory(models.Model):
    """Year-wise project categories managed by Admin."""

    academic_year = models.ForeignKey(
        'students.AcademicYear',
        on_delete=models.CASCADE,
        related_name='categories',
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['academic_year__year_number', 'name']
        unique_together = ('academic_year', 'name')
        verbose_name_plural = 'Project Categories'

    def __str__(self):
        return f'{self.academic_year.name} - {self.name}'


class Project(models.Model):
    """Core One Student, One Project record tracking full lifecycle."""

    STATUS_DRAFT = 'DRAFT'
    STATUS_NOT_STARTED = 'NOT_STARTED'
    STATUS_PROPOSAL_PENDING = 'PROPOSAL_PENDING'
    STATUS_MODIFICATION_REQUESTED = 'MODIFICATION_REQUESTED'
    STATUS_PROPOSAL_APPROVED = 'PROPOSAL_APPROVED'
    STATUS_IN_PROGRESS = 'IN_PROGRESS'
    STATUS_UNDER_REVIEW = 'UNDER_REVIEW'
    STATUS_ON_HOLD = 'ON_HOLD'
    STATUS_COMPLETED = 'COMPLETED'
    STATUS_REJECTED = 'REJECTED'

    STATUS_CHOICES = [
        (STATUS_DRAFT, 'Draft'),
        (STATUS_NOT_STARTED, 'Not Started'),
        (STATUS_PROPOSAL_PENDING, 'Proposal Pending'),
        (STATUS_MODIFICATION_REQUESTED, 'Modification Requested'),
        (STATUS_PROPOSAL_APPROVED, 'Proposal Approved'),
        (STATUS_IN_PROGRESS, 'In Progress'),
        (STATUS_UNDER_REVIEW, 'Under Review'),
        (STATUS_ON_HOLD, 'On Hold'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    TYPE_INDIVIDUAL = 'INDIVIDUAL'
    TYPE_TEAM = 'TEAM'
    TYPE_CHOICES = [
        (TYPE_INDIVIDUAL, 'Individual Project'),
        (TYPE_TEAM, 'Team Project'),
    ]

    project_id = models.CharField(max_length=30, unique=True, db_index=True, blank=True)
    student = models.ForeignKey(
        'students.StudentProfile',
        on_delete=models.CASCADE,
        related_name='projects',
    )
    title = models.CharField(max_length=255, db_index=True)
    category = models.ForeignKey(
        ProjectCategory,
        on_delete=models.PROTECT,
        related_name='projects',
    )
    academic_year = models.ForeignKey(
        'students.AcademicYear',
        on_delete=models.PROTECT,
        related_name='projects',
    )
    domain = models.CharField(max_length=150, db_index=True)
    problem_statement = models.TextField()
    description = models.TextField()
    objectives = models.TextField()
    proposed_solution = models.TextField()
    technology_stack = models.CharField(max_length=500)
    expected_outcome = models.TextField()
    start_date = models.DateField(null=True, blank=True)
    expected_completion_date = models.DateField(null=True, blank=True, db_index=True)
    actual_completion_date = models.DateField(null=True, blank=True)
    project_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_INDIVIDUAL)
    team_member_details = models.TextField(blank=True)
    assigned_mentor = models.ForeignKey(
        'students.FacultyMentor',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='projects',
    )
    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default=STATUS_DRAFT,
        db_index=True,
    )
    overall_progress = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
    )
    github_repo_url = models.URLField(blank=True)
    github_last_updated_at = models.DateTimeField(null=True, blank=True)
    github_last_commit_note = models.CharField(max_length=255, blank=True)
    deployment_url = models.URLField(blank=True)
    demo_video_url = models.URLField(blank=True)
    admin_remarks = models.TextField(blank=True)
    is_archived = models.BooleanField(default=False, db_index=True)
    reopen_reason = models.TextField(blank=True)
    showcase_approved = models.BooleanField(default=False, db_index=True)
    last_activity_at = models.DateTimeField(default=timezone.now, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        indexes = [
            models.Index(fields=['status', 'academic_year']),
            models.Index(fields=['expected_completion_date', 'status']),
        ]

    def save(self, *args, **kwargs):
        if not self.project_id:
            year = timezone.now().year
            prefix = f'PRJ-{year}-'
            last = (
                Project.objects.filter(project_id__startswith=prefix)
                .order_by('-project_id')
                .first()
            )
            next_num = 1
            if last and last.project_id:
                try:
                    next_num = int(last.project_id.split('-')[-1]) + 1
                except ValueError:
                    next_num = Project.objects.count() + 1
            self.project_id = f'{prefix}{next_num:04d}'
        if not self.assigned_mentor and self.student and self.student.assigned_mentor:
            self.assigned_mentor = self.student.assigned_mentor
        super().save(*args, **kwargs)

    @property
    def current_phase(self):
        active = self.phases.exclude(status='APPROVED').order_by('phase_number').first()
        if active:
            return active
        return self.phases.order_by('-phase_number').first()

    @property
    def is_delayed(self):
        if self.status == self.STATUS_COMPLETED or not self.expected_completion_date:
            return False
        return timezone.localdate() > self.expected_completion_date

    @property
    def days_delayed(self):
        if not self.is_delayed:
            return 0
        return (timezone.localdate() - self.expected_completion_date).days

    @property
    def days_remaining(self):
        if not self.expected_completion_date:
            return None
        return (self.expected_completion_date - timezone.localdate()).days

    @property
    def deadline_state(self):
        if self.status == self.STATUS_COMPLETED:
            return 'Completed'
        if self.is_delayed:
            return 'Delayed'
        remaining = self.days_remaining
        if remaining is not None and remaining <= 14:
            return 'Approaching Deadline'
        return 'On Track'

    def has_student_access(self, user):
        if not user or not user.is_authenticated:
            return False
        if user.is_staff_reviewer:
            return True
        if not hasattr(user, 'student_profile'):
            return False
        sp = user.student_profile
        if self.student_id == sp.id:
            return True
        return self.team_members.filter(student=sp).exists()

    def recalculate_progress(self, save=True):
        """
        Consistent weighted progress calculation:
        - 50% weight: Approved phases (out of total phases, usually 10)
        - 25% weight: Completed tasks (if tasks exist, else proportional to phases)
        - 25% weight: Latest verified/submitted progress update percentage
        Students cannot artificially set 100%; 100% requires COMPLETED status / Phase 10 approval.
        """
        if self.status == self.STATUS_COMPLETED:
            self.overall_progress = Decimal('100.00')
            if save:
                self.save(update_fields=['overall_progress', 'updated_at'])
            return self.overall_progress

        total_phases = self.phases.count() or 10
        approved_phases = self.phases.filter(status='APPROVED').count()
        phase_score = (Decimal(approved_phases) / Decimal(total_phases)) * Decimal('50.00')

        total_tasks = self.tasks.count()
        if total_tasks > 0:
            completed_tasks = self.tasks.filter(status='COMPLETED').count()
            task_score = (Decimal(completed_tasks) / Decimal(total_tasks)) * Decimal('25.00')
        else:
            task_score = (Decimal(approved_phases) / Decimal(total_phases)) * Decimal('25.00')

        latest_update = self.progress_updates.order_by('-update_date', '-created_at').first()
        if latest_update:
            update_score = (latest_update.progress_percentage / Decimal('100.00')) * Decimal('25.00')
        else:
            update_score = Decimal('0.00')

        computed = (phase_score + task_score + update_score).quantize(Decimal('0.01'))
        if computed >= Decimal('100.00') and self.status != self.STATUS_COMPLETED:
            computed = Decimal('95.00')
        self.overall_progress = max(Decimal('0.00'), min(Decimal('100.00'), computed))
        if save:
            self.save(update_fields=['overall_progress', 'updated_at'])
        return self.overall_progress

    def performance_band(self):
        """Determine performance band using actual progress, review history and deadlines."""
        prog = float(self.overall_progress)
        rejected_count = self.phases.filter(status='REJECTED').count() + self.proposal_history.filter(
            action='REJECTED'
        ).count()
        if self.status == self.STATUS_COMPLETED or (prog >= 75 and not self.is_delayed and rejected_count == 0):
            return 'Excellent Progress'
        if prog >= 50 and not self.is_delayed:
            return 'Good Progress'
        if prog >= 25 and self.days_delayed <= 7:
            return 'Average Progress'
        return 'Needs Attention'

    def risk_flags(self):
        """Identify automated academic & schedule risks."""
        flags = []
        now = timezone.now()
        today = timezone.localdate()

        if self.status in (self.STATUS_COMPLETED, self.STATUS_REJECTED, self.STATUS_DRAFT):
            return flags

        # 1. No activity for 14 days
        if self.last_activity_at and (now - self.last_activity_at) > timedelta(days=14):
            flags.append('Inactive for 14+ days')

        # 2. Missing weekly update (>7 days since last progress update for active projects)
        if self.status in (self.STATUS_PROPOSAL_APPROVED, self.STATUS_IN_PROGRESS, self.STATUS_UNDER_REVIEW):
            latest_upd = self.progress_updates.order_by('-update_date').first()
            if not latest_upd or (today - latest_upd.update_date).days > 7:
                flags.append('Missing weekly progress update')

        # 3. Missed milestones
        missed_ms = self.milestones.filter(is_completed=False, target_date__lt=today).count()
        if missed_ms:
            flags.append(f'{missed_ms} missed milestone(s)')

        # 4. Repeated rejected submissions
        rej_subs = (
            self.proposal_history.filter(action__in=['REJECTED', 'MODIFICATION_REQUESTED']).count()
            + sum(p.submissions.filter(status__in=['REJECTED', 'MODIFICATION_REQUESTED']).count() for p in self.phases.all())
        )
        if rej_subs >= 2:
            flags.append(f'Repeated revisions/rejections ({rej_subs})')

        # 5. Approaching or overdue deadline
        if self.is_delayed:
            flags.append(f'Overdue by {self.days_delayed} day(s)')
        elif self.days_remaining is not None and 0 <= self.days_remaining <= 14:
            flags.append(f'Deadline in {self.days_remaining} day(s)')

        return flags

    def __str__(self):
        return f'{self.project_id} - {self.title}'


class ProjectTeamMember(models.Model):
    """Individual student ownership records for team projects."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='team_members')
    student = models.ForeignKey(
        'students.StudentProfile',
        on_delete=models.CASCADE,
        related_name='team_memberships',
    )
    role = models.CharField(max_length=100, default='Team Member')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('project', 'student')

    def __str__(self):
        return f'{self.student.full_name} in {self.project.project_id} ({self.role})'


class ProposalHistory(models.Model):
    """Immutable history of project proposal submissions and Admin decisions."""

    ACTION_CHOICES = [
        ('DRAFT_SAVED', 'Draft Saved'),
        ('SUBMITTED', 'Proposal Submitted'),
        ('RESUBMITTED', 'Proposal Resubmitted'),
        ('APPROVED', 'Proposal Approved'),
        ('REJECTED', 'Proposal Rejected'),
        ('MODIFICATION_REQUESTED', 'Modifications Requested'),
        ('REOPENED', 'Project Reopened'),
    ]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='proposal_history')
    version = models.PositiveIntegerField(default=1)
    action = models.CharField(max_length=30, choices=ACTION_CHOICES)
    remarks = models.TextField(blank=True)
    snapshot = models.JSONField(default=dict, blank=True)
    acted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.project.project_id} v{self.version} - {self.get_action_display()}'


class ProjectDocument(models.Model):
    """Secured project documents organized by Year/Student/Project/Phase."""

    DOC_TYPES = [
        ('PROPOSAL_PDF', 'Project Proposal PDF'),
        ('ARCHITECTURE', 'Architecture Diagram'),
        ('FLOWCHART', 'Flowchart / ER Diagram'),
        ('SCREENSHOT', 'Application Screenshot'),
        ('SOURCE_CODE_ZIP', 'Source Code ZIP'),
        ('PROJECT_REPORT', 'Project Report PDF'),
        ('PPT', 'Presentation (PPT/PPTX)'),
        ('TESTING_DOC', 'Testing Document'),
        ('REFERENCE', 'Reference Document'),
        ('OTHER', 'Other Supporting Document'),
    ]

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='documents')
    phase = models.ForeignKey(
        'phases.ProjectPhase',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='documents',
    )
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    document_type = models.CharField(max_length=30, choices=DOC_TYPES, default='OTHER')
    title = models.CharField(max_length=200)
    file = models.FileField(
        upload_to=project_document_upload_path,
        validators=[validate_safe_document],
    )
    original_filename = models.CharField(max_length=255, blank=True)
    file_size = models.PositiveBigIntegerField(default=0)
    description = models.TextField(blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-uploaded_at']

    def save(self, *args, **kwargs):
        if self.file:
            self.original_filename = os.path.basename(self.file.name)
            try:
                self.file_size = self.file.size
            except Exception:
                pass
        super().save(*args, **kwargs)

    @property
    def is_image(self):
        ext = os.path.splitext(self.original_filename or '')[1].lower()
        return ext in {'.png', '.jpg', '.jpeg', '.webp'}

    @property
    def is_pdf(self):
        ext = os.path.splitext(self.original_filename or '')[1].lower()
        return ext == '.pdf'

    def __str__(self):
        return f'{self.project.project_id} - {self.title}'


class ProjectShowcase(models.Model):
    """Publicly showcased completed projects approved by Admin."""

    project = models.OneToOneField(Project, on_delete=models.CASCADE, related_name='showcase')
    tagline = models.CharField(max_length=200)
    highlight_summary = models.TextField()
    featured_image = models.ImageField(
        upload_to='showcase/',
        blank=True,
        null=True,
        validators=[validate_safe_image],
    )
    demo_link = models.URLField(blank=True)
    is_featured = models.BooleanField(default=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    approved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-approved_at']

    def __str__(self):
        return f'Showcase: {self.project.title}'
