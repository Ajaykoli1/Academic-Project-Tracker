from django.conf import settings
from django.db import models
from projects.validators import validate_safe_document


class Feedback(models.Model):
    """Structured faculty/admin feedback on a student's project."""

    CATEGORY_CHOICES = [
        ('TECHNICAL', 'Technical Implementation'),
        ('PROBLEM_STATEMENT', 'Problem Statement'),
        ('DESIGN', 'Project Design'),
        ('CODING_QUALITY', 'Coding Quality'),
        ('DOCUMENTATION', 'Documentation'),
        ('INNOVATION', 'Innovation'),
        ('PRESENTATION', 'Presentation'),
        ('OVERALL', 'Overall Progress'),
    ]

    PRIORITY_LOW = 'LOW'
    PRIORITY_MEDIUM = 'MEDIUM'
    PRIORITY_HIGH = 'HIGH'
    PRIORITY_CHOICES = [
        (PRIORITY_LOW, 'Low'),
        (PRIORITY_MEDIUM, 'Medium'),
        (PRIORITY_HIGH, 'High'),
    ]

    STATUS_PENDING = 'PENDING'
    STATUS_CLARIFICATION = 'CLARIFICATION_REQUESTED'
    STATUS_ADDRESSED = 'ADDRESSED'
    STATUS_RESOLVED = 'RESOLVED'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending Student Action'),
        (STATUS_CLARIFICATION, 'Clarification Requested'),
        (STATUS_ADDRESSED, 'Addressed by Student'),
        (STATUS_RESOLVED, 'Resolved'),
    ]

    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='feedbacks',
    )
    student = models.ForeignKey(
        'students.StudentProfile',
        on_delete=models.CASCADE,
        related_name='feedbacks',
    )
    given_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='given_feedbacks',
    )
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default='OVERALL')
    description = models.TextField()
    improvement_suggestions = models.TextField()
    priority = models.CharField(max_length=15, choices=PRIORITY_CHOICES, default=PRIORITY_MEDIUM, db_index=True)
    response_deadline = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    addressed_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.project.project_id} - {self.get_category_display()} ({self.get_priority_display()})'


class FeedbackReply(models.Model):
    """Conversation replies, clarifications, and revised work uploads on feedback."""

    ACTION_CHOICES = [
        ('REPLY', 'Reply'),
        ('CLARIFICATION', 'Ask Clarification'),
        ('MARK_ADDRESSED', 'Mark as Addressed'),
        ('RESOLVED', 'Mark Resolved'),
    ]

    feedback = models.ForeignKey(Feedback, on_delete=models.CASCADE, related_name='replies')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    message = models.TextField()
    revised_work_file = models.FileField(
        upload_to='feedback/revisions/',
        blank=True,
        null=True,
        validators=[validate_safe_document],
    )
    action_taken = models.CharField(max_length=25, choices=ACTION_CHOICES, default='REPLY')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'Reply on Feedback #{self.feedback_id}'
