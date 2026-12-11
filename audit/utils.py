from .models import AuditLog


def get_client_ip(request):
    if not request:
        return None
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def log_audit(user, action, description, target_model='', target_id='', metadata=None, request=None):
    """Record an immutable audit entry for key actions across the application."""
    AuditLog.objects.create(
        user=user if (user and getattr(user, 'is_authenticated', False)) else None,
        action=action,
        target_model=target_model,
        target_id=str(target_id) if target_id else '',
        description=description,
        metadata=metadata or {},
        ip_address=get_client_ip(request),
    )
