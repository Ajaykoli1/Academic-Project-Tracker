from decimal import Decimal
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from projects.validators import validate_safe_document, validate_safe_image


class ProgressUpdate(models.Model):
    """Weekly or periodic progress updates submitted by students."""

    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='progress_updates',
    )
    phase = models.ForeignKey(
        'phases.ProjectPhase',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='progress_updates',
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='submitted_progress_updates',
    )
    update_date = models.DateField(db_index=True)
    progress_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
    )
    work_completed = models.TextField()
    work_in_progress = models.TextField()
    challenges_faced = models.TextField(blank=True)
    next_week_plan = models.TextField()
    github_commit_url = models.URLField(blank=True)
    screenshot = models.ImageField(
        upload_to='progress/screenshots/',
        blank=True,
        null=True,
        validators=[validate_safe_image],
    )
    supporting_document = models.FileField(
        upload_to='progress/docs/',
        blank=True,
        null=True,
        validators=[validate_safe_document],
    )
    admin_comment = models.TextField(blank=True)
    commented_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='commented_progress_updates',
    )
    commented_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-update_date', '-created_at']

    def __str__(self):
        return f'{self.project.project_id} ({self.update_date}) - {self.progress_percentage}%'


class ProgressHistory(models.Model):
    """Immutable audit trail of every progress submission and edit."""

    EVENT_CREATED = 'CREATED'
    EVENT_EDITED = 'EDITED'
    EVENT_COMMENTED = 'ADMIN_COMMENTED'
    EVENT_CHOICES = [
        (EVENT_CREATED, 'Submitted'),
        (EVENT_EDITED, 'Edited'),
        (EVENT_COMMENTED, 'Admin Commented'),
    ]

    progress_update = models.ForeignKey(
        ProgressUpdate,
        on_delete=models.CASCADE,
        related_name='history_entries',
    )
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='progress_history',
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
    )
    event_type = models.CharField(max_length=25, choices=EVENT_CHOICES, default=EVENT_CREATED)
    previous_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    new_percentage = models.DecimalField(max_digits=5, decimal_places=2)
    snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        verbose_name_plural = 'Progress Histories'

    def __str__(self):
        return f'{self.project.project_id} - {self.event_type} ({self.new_percentage}%)'
