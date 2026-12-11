from django.conf import settings
from django.db import models
from django.utils import timezone
from projects.validators import validate_safe_document


class StudentQuery(models.Model):
    """Ticket-style student query and Admin communication model."""

    CATEGORY_CHOICES = [
        ('PROJECT_IDEAS', 'Project Ideas'),
        ('TECHNICAL', 'Technical Difficulties'),
        ('TECH_SELECTION', 'Technology Selection'),
        ('SUBMISSION', 'Project Submission'),
        ('DEADLINES', 'Project Deadlines'),
        ('FEEDBACK', 'Faculty Feedback'),
        ('GENERAL', 'General Project Question'),
    ]

    STATUS_OPEN = 'OPEN'
    STATUS_IN_PROGRESS = 'IN_PROGRESS'
    STATUS_ANSWERED = 'ANSWERED'
    STATUS_RESOLVED = 'RESOLVED'
    STATUS_CHOICES = [
        (STATUS_OPEN, 'Open'),
        (STATUS_IN_PROGRESS, 'In Progress'),
        (STATUS_ANSWERED, 'Answered'),
        (STATUS_RESOLVED, 'Resolved'),
    ]

    query_id = models.CharField(max_length=30, unique=True, db_index=True, blank=True)
    student = models.ForeignKey(
        'students.StudentProfile',
        on_delete=models.CASCADE,
        related_name='queries',
    )
    project = models.ForeignKey(
        'projects.Project',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='queries',
    )
    subject = models.CharField(max_length=255, db_index=True)
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default='GENERAL')
    description = models.TextField()
    attachment = models.FileField(
        upload_to='queries/attachments/',
        blank=True,
        null=True,
        validators=[validate_safe_document],
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-updated_at']
        verbose_name_plural = 'Student Queries'

    def save(self, *args, **kwargs):
        if not self.query_id:
            year = timezone.now().year
            prefix = f'QRY-{year}-'
            last = StudentQuery.objects.filter(query_id__startswith=prefix).order_by('-query_id').first()
            next_num = 1
            if last and last.query_id:
                try:
                    next_num = int(last.query_id.split('-')[-1]) + 1
                except ValueError:
                    next_num = StudentQuery.objects.count() + 1
            self.query_id = f'{prefix}{next_num:04d}'
        super().save(*args, **kwargs)

    @property
    def latest_admin_reply(self):
        return self.messages.filter(sender__role='ADMIN').order_by('-created_at').first()

    def __str__(self):
        return f'{self.query_id} - {self.subject}'


class QueryMessage(models.Model):
    """Conversation thread messages for a StudentQuery."""

    query = models.ForeignKey(StudentQuery, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    message = models.TextField()
    attachment = models.FileField(
        upload_to='queries/messages/',
        blank=True,
        null=True,
        validators=[validate_safe_document],
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'{self.query.query_id} message by {self.sender}'
