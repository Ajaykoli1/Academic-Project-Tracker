from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from . import views

app_name = 'accounts'

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('faculty-login/', views.faculty_login_view, name='faculty_login'),
    path('admin-login/', views.admin_login_view, name='admin_login'),
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),
    path('redirect/', views.dashboard_redirect_view, name='dashboard_redirect'),
    path('pending-approval/', views.pending_approval_view, name='pending_approval'),
    path('account-rejected/', views.account_rejected_view, name='account_rejected'),
    path('approvals/', views.admin_student_approvals_view, name='student_approvals'),
    path('approvals/<int:user_id>/approve/', views.approve_student_view, name='approve_student'),
    path('approvals/<int:user_id>/reject/', views.reject_student_view, name='reject_student'),
    path('faculty-management/', views.admin_faculty_management_view, name='manage_faculty'),
    path('faculty-management/<int:user_id>/toggle/', views.admin_toggle_faculty_status_view, name='toggle_faculty_status'),
    # Password Reset Flow
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='accounts/password_reset.html',
            email_template_name='accounts/password_reset_email.txt',
            success_url=reverse_lazy('accounts:password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(template_name='accounts/password_reset_done.html'),
        name='password_reset_done',
    ),
    path(
        'reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='accounts/password_reset_confirm.html',
            success_url=reverse_lazy('accounts:password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'reset/done/',
        auth_views.PasswordResetCompleteView.as_view(template_name='accounts/password_reset_complete.html'),
        name='password_reset_complete',
    ),
]
