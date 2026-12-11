from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from audit.utils import log_audit
from notifications.models import notify_admins, notify_user
from students.models import FacultyMentor, Section, StudentProfile

from .decorators import admin_required
from .forms import AdminCreateFacultyForm, AdminLoginForm, FacultyLoginForm, StudentLoginForm, StudentRegistrationForm
from .models import User


def _find_user_by_identifier(identifier):
    identifier = identifier.strip()
    return User.objects.filter(Q(username__iexact=identifier) | Q(email__iexact=identifier)).first()


def login_view(request):
    """Student login view with login-attempt lockout and approval status handling."""
    if request.user.is_authenticated:
        return redirect('accounts:dashboard_redirect')

    form = StudentLoginForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        identifier = form.cleaned_data['identifier']
        password = form.cleaned_data['password']
        candidate = _find_user_by_identifier(identifier)

        if candidate and candidate.is_account_locked():
            messages.error(
                request,
                'Too many failed login attempts. Your account is temporarily locked. Please try again later.',
            )
            log_audit(
                candidate,
                'LOGIN_LOCKED',
                f'Locked login attempt for {identifier}.',
                'User',
                candidate.id,
                request=request,
            )
            return render(request, 'accounts/login.html', {'form': form})

        auth_username = candidate.username if candidate else identifier
        user = authenticate(request, username=auth_username, password=password)

        if user is not None:
            if user.is_admin_user:
                messages.info(request, 'Administrators must sign in through the Admin Login portal.')
                return redirect('accounts:admin_login')
            if user.is_faculty_user:
                messages.info(request, 'Faculty members must sign in through the Faculty Login portal.')
                return redirect('accounts:faculty_login')

            user.reset_login_attempts()
            login(request, user)
            log_audit(user, 'LOGIN', f'Student {user.username} logged in.', 'User', user.id, request=request)

            if user.approval_status == User.APPROVAL_PENDING:
                return redirect('accounts:pending_approval')
            if user.approval_status == User.APPROVAL_REJECTED:
                return redirect('accounts:account_rejected')
            return redirect('students:dashboard')
        else:
            if candidate:
                candidate.register_failed_attempt(
                    max_attempts=settings.MAX_LOGIN_ATTEMPTS,
                    lockout_minutes=settings.LOGIN_LOCKOUT_MINUTES,
                )
            log_audit(
                candidate,
                'LOGIN_FAILED',
                f'Failed student login attempt for {identifier}.',
                'User',
                candidate.id if candidate else '',
                request=request,
            )
            messages.error(request, 'Invalid Enrollment ID / Email or password.')

    return render(request, 'accounts/login.html', {'form': form})


def faculty_login_view(request):
    """Dedicated Faculty login portal (accounts created exclusively by Admin)."""
    if request.user.is_authenticated:
        return redirect('accounts:dashboard_redirect')

    form = FacultyLoginForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        identifier = form.cleaned_data['username']
        password = form.cleaned_data['password']
        candidate = _find_user_by_identifier(identifier)

        if candidate and candidate.is_account_locked():
            messages.error(request, 'Account temporarily locked due to repeated failed attempts.')
            return render(request, 'accounts/faculty_login.html', {'form': form})

        auth_username = candidate.username if candidate else identifier
        user = authenticate(request, username=auth_username, password=password)

        if user is not None and user.is_faculty_user:
            user.reset_login_attempts()
            login(request, user)
            log_audit(user, 'FACULTY_LOGIN', f'Faculty {user.username} logged in.', 'User', user.id, request=request)
            return redirect('students:faculty_dashboard')
        elif user is not None and user.is_admin_user:
            messages.info(request, 'Administrators should sign in through the Admin Login portal.')
            return redirect('accounts:admin_login')
        elif user is not None:
            messages.error(request, 'This portal is restricted to Faculty accounts. Please use Student Login.')
        else:
            if candidate:
                candidate.register_failed_attempt(
                    max_attempts=settings.MAX_LOGIN_ATTEMPTS,
                    lockout_minutes=settings.LOGIN_LOCKOUT_MINUTES,
                )
            log_audit(
                candidate,
                'FACULTY_LOGIN_FAILED',
                f'Failed faculty login attempt for {identifier}.',
                'User',
                candidate.id if candidate else '',
                request=request,
            )
            messages.error(request, 'Invalid Faculty credentials or account inactive.')

    return render(request, 'accounts/faculty_login.html', {'form': form})


def admin_login_view(request):
    """Dedicated Admin login portal."""
    if request.user.is_authenticated:
        return redirect('accounts:dashboard_redirect')

    form = AdminLoginForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        identifier = form.cleaned_data['username']
        password = form.cleaned_data['password']
        candidate = _find_user_by_identifier(identifier)

        if candidate and candidate.is_account_locked():
            messages.error(request, 'Account temporarily locked due to repeated failed attempts.')
            return render(request, 'accounts/admin_login.html', {'form': form})

        auth_username = candidate.username if candidate else identifier
        user = authenticate(request, username=auth_username, password=password)

        if user is not None and user.is_admin_user:
            user.reset_login_attempts()
            login(request, user)
            log_audit(user, 'ADMIN_LOGIN', f'Admin {user.username} logged in.', 'User', user.id, request=request)
            return redirect('reports:admin_dashboard')
        elif user is not None:
            messages.error(request, 'This portal is restricted to Administrators.')
        else:
            if candidate:
                candidate.register_failed_attempt(
                    max_attempts=settings.MAX_LOGIN_ATTEMPTS,
                    lockout_minutes=settings.LOGIN_LOCKOUT_MINUTES,
                )
            log_audit(
                candidate,
                'ADMIN_LOGIN_FAILED',
                f'Failed admin login attempt for {identifier}.',
                'User',
                candidate.id if candidate else '',
                request=request,
            )
            messages.error(request, 'Invalid Administrator credentials.')

    return render(request, 'accounts/admin_login.html', {'form': form})


def register_view(request):
    """Student self-registration with duplicate checks and optional Admin approval."""
    if request.user.is_authenticated:
        return redirect('accounts:dashboard_redirect')

    form = StudentRegistrationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        approval_status = (
            User.APPROVAL_PENDING if settings.REQUIRE_STUDENT_APPROVAL else User.APPROVAL_APPROVED
        )
        name_parts = data['full_name'].strip().split(' ', 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else ''

        with transaction.atomic():
            user = User.objects.create_user(
                username=data['enrollment_number'],
                email=data['email'],
                password=data['password'],
                first_name=first_name,
                last_name=last_name,
                role=User.ROLE_STUDENT,
                approval_status=approval_status,
                mobile_number=data['mobile_number'],
            )
            section_obj, _ = Section.objects.get_or_create(
                name=data['section'],
                academic_year=data['academic_year'],
                department=data['department'],
            )
            student_profile = StudentProfile.objects.create(
                user=user,
                enrollment_number=data['enrollment_number'],
                full_name=data['full_name'].strip(),
                mobile_number=data['mobile_number'],
                academic_year=data['academic_year'],
                semester=data['semester'],
                department=data['department'],
                section=section_obj,
                section_label=data['section'],
                batch=data['batch'].strip(),
            )

        log_audit(
            user,
            'STUDENT_REGISTERED',
            f'Student {student_profile.full_name} ({student_profile.enrollment_number}) registered.',
            'StudentProfile',
            student_profile.id,
            request=request,
        )
        notify_admins(
            title='New Student Registration',
            message=f'{student_profile.full_name} ({student_profile.enrollment_number}) registered for {student_profile.academic_year.name}.',
            category='ACCOUNT',
            link_url='/accounts/approvals/',
            sender=user,
        )

        login(request, user)
        if approval_status == User.APPROVAL_PENDING:
            messages.info(
                request,
                'Registration successful! Your account is pending Administrator approval.',
            )
            return redirect('accounts:pending_approval')

        messages.success(request, 'Welcome to Academic Project Tracker! Your account is active.')
        return redirect('students:dashboard')

    return render(request, 'accounts/register.html', {'form': form})


@login_required
def logout_view(request):
    user = request.user
    log_audit(user, 'LOGOUT', f'User {user.username} logged out.', 'User', user.id, request=request)
    logout(request)
    messages.success(request, 'You have been securely logged out.')
    return redirect('accounts:login')


@login_required
def dashboard_redirect_view(request):
    if request.user.is_admin_user:
        return redirect('reports:admin_dashboard')
    if request.user.is_faculty_user:
        return redirect('students:faculty_dashboard')
    if request.user.approval_status == User.APPROVAL_PENDING:
        return redirect('accounts:pending_approval')
    if request.user.approval_status == User.APPROVAL_REJECTED:
        return redirect('accounts:account_rejected')
    return redirect('students:dashboard')


@login_required
def pending_approval_view(request):
    if request.user.is_staff_reviewer or request.user.approval_status == User.APPROVAL_APPROVED:
        return redirect('accounts:dashboard_redirect')
    return render(request, 'accounts/pending_approval.html')


@login_required
def account_rejected_view(request):
    if request.user.is_staff_reviewer or request.user.approval_status == User.APPROVAL_APPROVED:
        return redirect('accounts:dashboard_redirect')
    return render(request, 'accounts/account_rejected.html')


@admin_required
def admin_faculty_management_view(request):
    """STRICTLY ADMIN-ONLY: Create and manage Faculty user accounts & mentor profiles."""
    form = AdminCreateFacultyForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        parts = data['full_name'].strip().split(' ', 1)
        with transaction.atomic():
            faculty_user = User.objects.create_user(
                username=data['username'],
                email=data['email'],
                password=data['password'],
                first_name=parts[0],
                last_name=parts[1] if len(parts) > 1 else '',
                role=User.ROLE_FACULTY,
                approval_status=User.APPROVAL_APPROVED,
                mobile_number=data.get('phone', ''),
                approved_by=request.user,
                approved_at=timezone.now(),
            )
            mentor, created = FacultyMentor.objects.get_or_create(
                email=data['email'],
                defaults={
                    'user': faculty_user,
                    'name': data['full_name'].strip(),
                    'phone': data.get('phone', ''),
                    'department': data.get('department'),
                    'designation': data['designation'],
                    'specialization': data.get('specialization', ''),
                    'is_active': True,
                },
            )
            if not created:
                mentor.user = faculty_user
                mentor.name = data['full_name'].strip()
                mentor.phone = data.get('phone', '') or mentor.phone
                mentor.department = data.get('department') or mentor.department
                mentor.designation = data['designation']
                mentor.specialization = data.get('specialization', '')
                mentor.is_active = True
                mentor.save()

        log_audit(
            request.user,
            'FACULTY_ACCOUNT_CREATED',
            f'Admin created Faculty account "{faculty_user.username}" ({mentor.name}).',
            'User',
            faculty_user.id,
            request=request,
        )
        messages.success(request, f'Faculty account "{faculty_user.username}" created for {mentor.name}.')
        return redirect('accounts:manage_faculty')

    faculty_accounts = (
        FacultyMentor.objects.select_related('user', 'department')
        .annotate(
            mentee_count=Count('mentees', distinct=True),
            project_count=Count('projects', distinct=True),
            avg_progress=Avg('projects__overall_progress'),
        )
        .order_by('name')
    )
    return render(
        request,
        'accounts/manage_faculty.html',
        {'form': form, 'faculty_accounts': faculty_accounts},
    )


@admin_required
def admin_toggle_faculty_status_view(request, user_id):
    """STRICTLY ADMIN-ONLY: Activate or deactivate a Faculty user account."""
    if request.method == 'POST':
        target = get_object_or_404(User, id=user_id, role=User.ROLE_FACULTY)
        target.is_active = not target.is_active
        target.save(update_fields=['is_active'])
        if hasattr(target, 'faculty_profile') and target.faculty_profile:
            target.faculty_profile.is_active = target.is_active
            target.faculty_profile.save(update_fields=['is_active'])
        log_audit(
            request.user,
            'FACULTY_STATUS_TOGGLED',
            f'Set Faculty "{target.username}" active={target.is_active}.',
            'User',
            target.id,
            request=request,
        )
        messages.info(request, f'Faculty "{target.username}" is now {"Active" if target.is_active else "Inactive"}.')
    return redirect('accounts:manage_faculty')


@admin_required
def admin_student_approvals_view(request):
    """Admin view to approve or reject student registrations."""
    status_filter = request.GET.get('status', 'PENDING')
    qs = StudentProfile.objects.select_related('user', 'academic_year', 'department', 'section')
    if status_filter in ('PENDING', 'APPROVED', 'REJECTED'):
        qs = qs.filter(user__approval_status=status_filter)

    search = request.GET.get('q', '').strip()
    if search:
        qs = qs.filter(
            Q(full_name__icontains=search)
            | Q(enrollment_number__icontains=search)
            | Q(user__email__icontains=search)
        )

    counts = {
        'pending': User.objects.filter(role=User.ROLE_STUDENT, approval_status='PENDING').count(),
        'approved': User.objects.filter(role=User.ROLE_STUDENT, approval_status='APPROVED').count(),
        'rejected': User.objects.filter(role=User.ROLE_STUDENT, approval_status='REJECTED').count(),
    }
    return render(
        request,
        'accounts/student_approvals.html',
        {
            'students': qs.order_by('-user__date_joined'),
            'status_filter': status_filter,
            'search': search,
            'counts': counts,
        },
    )


@admin_required
def approve_student_view(request, user_id):
    if request.method != 'POST':
        return redirect('accounts:student_approvals')
    target_user = get_object_or_404(User, id=user_id, role=User.ROLE_STUDENT)
    target_user.approval_status = User.APPROVAL_APPROVED
    target_user.approved_by = request.user
    target_user.approved_at = timezone.now()
    target_user.rejection_reason = ''
    target_user.save(update_fields=['approval_status', 'approved_by', 'approved_at', 'rejection_reason'])

    log_audit(
        request.user,
        'ACCOUNT_APPROVED',
        f'Approved student account {target_user.username}.',
        'User',
        target_user.id,
        request=request,
    )
    notify_user(
        target_user,
        title='Account Approved',
        message='Your Academic Project Tracker student account has been approved. You can now register and manage your project.',
        category='ACCOUNT',
        link_url='/students/dashboard/',
        sender=request.user,
        send_email_copy=True,
    )
    messages.success(request, f'Student {target_user.display_name} has been approved.')
    return redirect(request.META.get('HTTP_REFERER', 'accounts:student_approvals'))


@admin_required
def reject_student_view(request, user_id):
    if request.method != 'POST':
        return redirect('accounts:student_approvals')
    target_user = get_object_or_404(User, id=user_id, role=User.ROLE_STUDENT)
    reason = request.POST.get('reason', '').strip() or 'Registration details could not be verified.'
    target_user.approval_status = User.APPROVAL_REJECTED
    target_user.rejection_reason = reason
    target_user.save(update_fields=['approval_status', 'rejection_reason'])

    log_audit(
        request.user,
        'ACCOUNT_REJECTED',
        f'Rejected student account {target_user.username}. Reason: {reason}',
        'User',
        target_user.id,
        request=request,
    )
    notify_user(
        target_user,
        title='Account Registration Status',
        message=f'Your student account registration was not approved. Reason: {reason}',
        category='ACCOUNT',
        sender=request.user,
    )
    messages.warning(request, f'Student {target_user.display_name} has been marked rejected.')
    return redirect(request.META.get('HTTP_REFERER', 'accounts:student_approvals'))
