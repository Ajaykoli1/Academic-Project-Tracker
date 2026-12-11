from functools import wraps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def admin_required(view_func):
    """Restrict view access strictly to Admin users."""
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_admin_user:
            messages.error(request, 'Access denied. Administrator privileges are required.')
            if request.user.is_faculty_user:
                return redirect('students:faculty_dashboard')
            return redirect('students:dashboard')
        return view_func(request, *args, **kwargs)
    return _wrapped


def staff_reviewer_required(view_func):
    """Allow Admin and Faculty users to monitor student progress, phases, feedback, and queries."""
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_staff_reviewer:
            messages.error(request, 'Access denied. Faculty or Administrator privileges are required.')
            return redirect('students:dashboard')
        return view_func(request, *args, **kwargs)
    return _wrapped


def faculty_required(view_func):
    """Allow Faculty users (and Admins)."""
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not (request.user.is_faculty_user or request.user.is_admin_user):
            messages.error(request, 'Access denied. Faculty privileges are required.')
            return redirect('students:dashboard')
        return view_func(request, *args, **kwargs)
    return _wrapped


def student_required(view_func):
    """Restrict view access to approved Student users with a valid StudentProfile."""
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if request.user.is_admin_user:
            return redirect('reports:admin_dashboard')
        if request.user.is_faculty_user:
            return redirect('students:faculty_dashboard')
        if request.user.approval_status == 'PENDING':
            return redirect('accounts:pending_approval')
        if request.user.approval_status == 'REJECTED':
            return redirect('accounts:account_rejected')
        if not hasattr(request.user, 'student_profile'):
            raise PermissionDenied('Student profile is not configured.')
        return view_func(request, *args, **kwargs)
    return _wrapped
