import os
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect
from django.urls import include, path, re_path
from django.views.static import serve


def home_redirect(request):
    if request.user.is_authenticated:
        return redirect('accounts:dashboard_redirect')
    return redirect('accounts:login')


@login_required
def protected_media_serve(request, path):
    """Ensure uploaded project files cannot be accessed anonymously or by unauthorized students."""
    normalized = path.replace('\\', '/').lstrip('/')
    # Only admins or authorized project members can view project-scoped media
    if normalized.startswith('documents/'):
        if not request.user.is_staff_reviewer:
            # Verify enrollment number matches path segment documents/<year>/<enrollment>/...
            parts = normalized.split('/')
            student_profile = getattr(request.user, 'student_profile', None)
            if not student_profile or len(parts) < 3:
                raise PermissionDenied('Unauthorized media access.')
            enrollment = parts[2]
            if student_profile.enrollment_number != enrollment:
                # Check if team member on the project_id in parts[3]
                from projects.models import Project
                proj_id = parts[3] if len(parts) > 3 else ''
                proj = Project.objects.filter(project_id=proj_id).first()
                if not proj or not proj.has_student_access(request.user):
                    raise PermissionDenied('Unauthorized document access.')
    elif normalized.startswith(('progress/', 'feedback/', 'queries/', 'tasks/')):
        if not request.user.is_staff_reviewer:
            # Restrict direct raw URL access for students; use authenticated views or check ownership
            raise PermissionDenied('Use authorized application views to access attachment files.')

    full_path = os.path.join(settings.MEDIA_ROOT, normalized)
    if not os.path.exists(full_path):
        raise Http404('File not found.')
    return serve(request, normalized, document_root=settings.MEDIA_ROOT)


urlpatterns = [
    path('', home_redirect, name='home'),
    path('dj-admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('students/', include('students.urls')),
    path('projects/', include('projects.urls')),
    path('phases/', include('phases.urls')),
    path('progress/', include('progress.urls')),
    path('feedback/', include('feedback.urls')),
    path('queries/', include('queries.urls')),
    path('tasks/', include('tasks.urls')),
    path('notifications/', include('notifications.urls')),
    path('evaluations/', include('evaluations.urls')),
    path('reports/', include('reports.urls')),
    path('audit/', include('audit.urls')),
    re_path(r'^media/(?P<path>.*)$', protected_media_serve, name='protected_media'),
]
