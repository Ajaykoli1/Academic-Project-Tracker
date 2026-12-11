from django.urls import path
from . import views

app_name = 'projects'

urlpatterns = [
    path('register/', views.project_register_view, name='register'),
    path('my-project/', views.student_my_project_view, name='my_project'),
    path('showcase/', views.project_showcase_view, name='showcase'),
    path('portfolio/', views.student_portfolio_view, name='my_portfolio'),
    path('portfolio/<int:student_id>/', views.student_portfolio_view, name='student_portfolio'),
    path('portfolio/<int:student_id>/pdf/', views.student_portfolio_pdf_view, name='student_portfolio_pdf'),
    path('documents/', views.project_documents_view, name='documents_default'),
    path('documents/download/<int:doc_id>/', views.protected_document_download_view, name='download_document'),
    path('admin/tracker/', views.admin_project_tracker_view, name='admin_tracker'),
    path('admin/categories/', views.admin_categories_view, name='admin_categories'),
    path('admin/categories/<int:cat_id>/toggle/', views.admin_category_toggle_view, name='admin_category_toggle'),
    path('admin/comparison/', views.admin_project_comparison_view, name='admin_comparison'),
    path('admin/risk-monitor/', views.admin_risk_monitor_view, name='admin_risk_monitor'),
    path('admin/<str:project_id>/proposal-action/', views.admin_proposal_action_view, name='admin_proposal_action'),
    path('admin/<str:project_id>/showcase-approve/', views.admin_approve_showcase_view, name='admin_approve_showcase'),
    path('admin/<str:project_id>/send-reminder/', views.admin_send_delay_reminder_view, name='admin_send_reminder'),
    path('<str:project_id>/', views.project_detail_view, name='detail'),
    path('<str:project_id>/edit/', views.project_edit_view, name='edit'),
    path('<str:project_id>/github/', views.project_github_update_view, name='github_update'),
    path('<str:project_id>/documents/', views.project_documents_view, name='documents'),
]
