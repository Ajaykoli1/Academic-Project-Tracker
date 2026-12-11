from django.db.models import Q


def global_ui_context(request):
    """Inject unread notification count and staff quick-badges into every template."""
    context = {
        'unread_notifications_count': 0,
        'recent_notifications': [],
        'pending_students_count': 0,
        'pending_proposals_count': 0,
        'unanswered_queries_count': 0,
    }
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return context

    try:
        from notifications.models import Notification
        unread_qs = Notification.objects.filter(recipient=user, is_read=False)
        context['unread_notifications_count'] = unread_qs.count()
        context['recent_notifications'] = list(
            Notification.objects.filter(recipient=user).order_by('-created_at')[:6]
        )

        if user.is_staff_reviewer:
            from projects.models import Project
            from queries.models import StudentQuery

            context['pending_proposals_count'] = Project.objects.filter(
                status=Project.STATUS_PROPOSAL_PENDING
            ).count()
            context['unanswered_queries_count'] = StudentQuery.objects.filter(
                Q(status=StudentQuery.STATUS_OPEN) | Q(status=StudentQuery.STATUS_IN_PROGRESS)
            ).count()

        if user.is_admin_user:
            from accounts.models import User
            context['pending_students_count'] = User.objects.filter(
                role=User.ROLE_STUDENT,
                approval_status=User.APPROVAL_PENDING,
            ).count()
    except Exception:
        pass

    return context
