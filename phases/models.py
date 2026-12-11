from datetime import timedelta
from django.conf import settings
from django.db import models
from django.utils import timezone


STANDARD_PHASES = [
    (
        1,
        'Project Registration',
        'Student registers the project and submits initial proposal details.',
        ['Project title & domain', 'Problem statement & objectives', 'Proposed technology stack'],
    ),
    (
        2,
        'Problem Identification',
        'Identify a real-world problem from college, community, school, or industry.',
        ['Problem statement', 'Background research', 'Problem justification'],
    ),
    (
        3,
        'Project Proposal',
        'Define complete project objectives, scope, methodology, and expected outcomes.',
        ['Project objectives', 'Proposed solution & scope', 'Technology stack & expected outcomes'],
    ),
    (
        4,
        'Project Design',
        'Architect the system, data model, flowcharts, and user interface wireframes.',
        ['System architecture', 'Flowchart & ER diagram', 'UI wireframes & database design'],
    ),
    (
        5,
        'Development',
        'Build the application features, maintain GitHub commits, and document progress.',
        ['Features implemented', 'Coding progress & screenshots', 'GitHub repository & challenges'],
    ),
    (
        6,
        'Testing',
        'Verify functionality with test cases, bug tracking, and iterative improvements.',
        ['Test cases', 'Testing results', 'Bugs identified & improvements made'],
    ),
    (
        7,
        'Final Implementation',
        'Deliver working end-to-end application with final source code and deployment link.',
        ['Working application', 'Final screenshots & deployment link', 'Final source code'],
    ),
    (
        8,
        'Final Documentation',
        'Compile the project report, user guide, technical documentation, and slides.',
        ['Project report', 'User & technical documentation', 'Presentation slides'],
    ),
    (
        9,
        'Final Demonstration',
        'Present the working project to the evaluation panel.',
        ['Live demonstration', 'Evaluation panel Q&A', 'Demo feedback notes'],
    ),
    (
        10,
        'Project Completion',
        'Admin verifies all requirements and marks the project as completed.',
        ['All deliverables verified', 'Evaluation finalized', 'Project sign-off'],
    ),
]


class ProjectPhase(models.Model):
    """Structured 10-phase project lifecycle tracking."""

    STATUS_LOCKED = 'LOCKED'
    STATUS_NOT_STARTED = 'NOT_STARTED'
    STATUS_IN_PROGRESS = 'IN_PROGRESS'
    STATUS_SUBMITTED = 'SUBMITTED'
    STATUS_APPROVED = 'APPROVED'
    STATUS_MODIFICATION_REQUESTED = 'MODIFICATION_REQUESTED'
    STATUS_REJECTED = 'REJECTED'

    STATUS_CHOICES = [
        (STATUS_LOCKED, 'Locked'),
        (STATUS_NOT_STARTED, 'Not Started'),
        (STATUS_IN_PROGRESS, 'In Progress'),
        (STATUS_SUBMITTED, 'Submitted for Review'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_MODIFICATION_REQUESTED, 'Modifications Requested'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='phases',
    )
    phase_number = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=120)
    description = models.TextField()
    required_items = models.JSONField(default=list, blank=True)
    start_date = models.DateField(null=True, blank=True)
    target_completion_date = models.DateField(null=True, blank=True)
    actual_completion_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default=STATUS_LOCKED,
        db_index=True,
    )
    is_mandatory = models.BooleanField(default=True)
    admin_override = models.BooleanField(default=False)
    override_reason = models.TextField(blank=True)
    faculty_remarks = models.TextField(blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_phases',
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['phase_number']
        unique_together = ('project', 'phase_number')

    @property
    def is_editable_by_student(self):
        return self.status in (
            self.STATUS_NOT_STARTED,
            self.STATUS_IN_PROGRESS,
            self.STATUS_MODIFICATION_REQUESTED,
            self.STATUS_REJECTED,
        )

    def unlock_next_phase(self):
        next_phase = ProjectPhase.objects.filter(
            project=self.project,
            phase_number=self.phase_number + 1,
        ).first()
        if next_phase and next_phase.status == self.STATUS_LOCKED:
            next_phase.status = self.STATUS_NOT_STARTED
            if not next_phase.start_date:
                next_phase.start_date = timezone.localdate()
            next_phase.save(update_fields=['status', 'start_date', 'updated_at'])
        return next_phase

    def __str__(self):
        return f'{self.project.project_id} - Phase {self.phase_number}: {self.name}'


class PhaseSubmission(models.Model):
    """Submission history for each project phase."""

    STATUS_SUBMITTED = 'SUBMITTED'
    STATUS_APPROVED = 'APPROVED'
    STATUS_MODIFICATION_REQUESTED = 'MODIFICATION_REQUESTED'
    STATUS_REJECTED = 'REJECTED'

    STATUS_CHOICES = [
        (STATUS_SUBMITTED, 'Submitted'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_MODIFICATION_REQUESTED, 'Modifications Requested'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    phase = models.ForeignKey(ProjectPhase, on_delete=models.CASCADE, related_name='submissions')
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='phase_submissions',
    )
    version = models.PositiveIntegerField(default=1)
    summary = models.TextField()
    details = models.JSONField(default=dict, blank=True)
    github_link = models.URLField(blank=True)
    external_link = models.URLField(blank=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_SUBMITTED)
    admin_remarks = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_phase_submissions',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-version', '-created_at']

    def __str__(self):
        return f'{self.phase} (Submission v{self.version})'


def initialize_project_phases(project, proposal_approved=False):
    """Create the 10 standard project phases for a project if they do not exist."""
    start = project.start_date or timezone.localdate()
    end = project.expected_completion_date or (start + timedelta(days=140))
    total_days = max((end - start).days, 30)
    step_days = max(total_days // 10, 3)

    created_phases = []
    for num, name, desc, req_items in STANDARD_PHASES:
        phase_start = start + timedelta(days=(num - 1) * step_days)
        phase_target = min(end, start + timedelta(days=num * step_days))
        if num == 10:
            phase_target = end

        if num == 1:
            status = ProjectPhase.STATUS_APPROVED if proposal_approved else ProjectPhase.STATUS_IN_PROGRESS
            actual = timezone.localdate() if proposal_approved else None
        elif num == 2:
            status = ProjectPhase.STATUS_NOT_STARTED if proposal_approved else ProjectPhase.STATUS_LOCKED
            actual = None
        else:
            status = ProjectPhase.STATUS_LOCKED
            actual = None

        phase, _ = ProjectPhase.objects.get_or_create(
            project=project,
            phase_number=num,
            defaults={
                'name': name,
                'description': desc,
                'required_items': req_items,
                'start_date': phase_start,
                'target_completion_date': phase_target,
                'actual_completion_date': actual,
                'status': status,
            },
        )
        created_phases.append(phase)
    return created_phases
