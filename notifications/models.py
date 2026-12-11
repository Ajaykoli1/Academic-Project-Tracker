from django.conf import settings
from django.core.mail import send_mail
from django.db import models
from django.utils import timezone


class Notification(models.Model):
    """In-app notifications for both Admin and Students."""

    CATEGORY_CHOICES = [
        ('ACCOUNT', 'Account & Registration'),
        ('PROPOSAL', 'Project Proposal'),
        ('PHASE', 'Project Phase'),
        ('PROGRESS', 'Progress Update'),
        ('FEEDBACK', 'Faculty Feedback'),
        ('QUERY', 'Query & Support'),
        ('TASK', 'Task & Milestone'),
        ('DEADLINE', 'Deadline Alert'),
        ('EVALUATION', 'Project Evaluation'),
        ('ANNOUNCEMENT', 'Announcement'),
        ('GENERAL', 'General'),
    ]

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sent_notifications',
    )
    title = models.CharField(max_length=255)
    message = models.TextField()
    category = models.CharField(max_length=25, choices=CATEGORY_CHOICES, default='GENERAL', db_index=True)
    link_url = models.CharField(max_length=500, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def mark_read(self):
        if not self.is_read:
            self.is_read = True
            self.read_at = timezone.now()
            self.save(update_fields=['is_read', 'read_at'])

    def __str__(self):
        return f'To {self.recipient}: {self.title}'


def notify_user(recipient, title, message, category='GENERAL', link_url='', sender=None, send_email_copy=False):
    """Create an in-app notification and optionally send an SMTP email copy."""
    if not recipient:
        return None
    notif = Notification.objects.create(
        recipient=recipient,
        sender=sender,
        title=title,
        message=message,
        category=category,
        link_url=link_url,
    )
    if send_email_copy and recipient.email and getattr(settings, 'EMAIL_HOST_USER', ''):
        try:
            send_mail(
                subject=f'[Academic Project Tracker] {title}',
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[recipient.email],
                fail_silently=True,
            )
        except Exception:
            pass
    return notif


def notify_admins(title, message, category='GENERAL', link_url='', sender=None):
    """Send an in-app notification to all active Admin users."""
    from django.contrib.auth import get_user_model
    User = get_user_model()
    admins = User.objects.filter(is_active=True).filter(
        models.Q(role='ADMIN') | models.Q(is_superuser=True)
    )
    created = [
        Notification(
            recipient=u,
            sender=sender,
            title=title,
            message=message,
            category=category,
            link_url=link_url,
        )
        for u in admins
    ]
    if created:
        Notification.objects.bulk_create(created)
    return len(created)


def notify_staff_reviewers(title, message, category='GENERAL', link_url='', sender=None):
    """Send an in-app notification to all active Admin and Faculty users."""
    from django.contrib.auth import get_user_model
    User = get_user_model()
    staff = User.objects.filter(is_active=True).filter(
        models.Q(role__in=['ADMIN', 'FACULTY']) | models.Q(is_superuser=True)
    )
    created = [
        Notification(
            recipient=u,
            sender=sender,
            title=title,
            message=message,
            category=category,
            link_url=link_url,
        )
        for u in staff
    ]
    if created:
        Notification.objects.bulk_create(created)
    return len(created)
