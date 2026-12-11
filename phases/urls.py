from django.urls import path
from . import views

app_name = 'phases'

urlpatterns = [
    path('', views.project_phases_view, name='my_phases'),
    path('project/<str:project_id>/', views.project_phases_view, name='project_phases'),
    path('<int:phase_id>/submit/', views.phase_submit_view, name='submit_phase'),
    path('<int:phase_id>/review/', views.admin_phase_review_view, name='admin_review_phase'),
]
