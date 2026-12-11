from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from accounts.decorators import admin_required
from .models import AuditLog


@admin_required
def audit_log_view(request):
    """Section 19.G: Filterable system & academic Audit Log."""
    qs = AuditLog.objects.select_related('user').order_by('-created_at')
    action_q = request.GET.get('action', '').strip()
    search = request.GET.get('q', '').strip()

    if action_q:
        qs = qs.filter(action__icontains=action_q)
    if search:
        qs = qs.filter(
            Q(description__icontains=search)
            | Q(user__username__icontains=search)
            | Q(target_model__icontains=search)
        )

    distinct_actions = AuditLog.objects.values_list('action', flat=True).distinct().order_by('action')
    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'audit/audit_log.html',
        {
            'page_obj': page_obj,
            'distinct_actions': distinct_actions,
            'action_q': action_q,
            'search': search,
        },
    )
