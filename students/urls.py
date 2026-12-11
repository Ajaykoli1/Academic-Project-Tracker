from django.urls import path
from . import views

app_name = 'students'

urlpatterns = [
    path('dashboard/', views.student_dashboard_view, name='dashboard'),
    path('faculty/dashboard/', views.faculty_dashboard_view, name='faculty_dashboard'),
    path('profile/', views.student_profile_view, name='profile'),
    path('admin/student/<int:student_id>/', views.admin_student_project_profile_view, name='admin_student_profile'),
    path('admin/student/<int:student_id>/assign-mentor/', views.admin_assign_mentor_view, name='admin_assign_mentor'),
    path('admin/student/<int:student_id>/toggle-multi-project/', views.admin_toggle_multiple_projects_view, name='toggle_multiple_projects'),
    path('admin/mentors/', views.admin_mentors_view, name='admin_mentors'),
    path('admin/bulk-import/', views.admin_bulk_import_view, name='admin_bulk_import'),
    path('admin/bulk-import/template/', views.admin_bulk_import_template_view, name='admin_bulk_import_template'),
]
