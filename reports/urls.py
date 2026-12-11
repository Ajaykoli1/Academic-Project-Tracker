from django.urls import path
from . import views

app_name = 'reports'

urlpatterns = [
    path('admin-dashboard/', views.admin_dashboard_view, name='admin_dashboard'),
    path('api/admin-charts/', views.api_admin_dashboard_charts, name='api_admin_charts'),
    path('api/project-charts/<str:project_id>/', views.api_project_charts, name='api_project_charts'),
    path('', views.reports_hub_view, name='hub'),
    path('export/<str:report_key>/<str:fmt>/', views.export_report_view, name='export'),
    path('student-pdf/<int:student_id>/', views.export_individual_student_report_pdf, name='individual_student_pdf'),
]
