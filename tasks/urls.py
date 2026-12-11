from django.urls import path
from . import views

app_name = 'tasks'

urlpatterns = [
    path('', views.task_list_view, name='list'),
    path('project/<str:project_id>/', views.task_list_view, name='project_tasks'),
    path('project/<str:project_id>/create/', views.task_create_view, name='create_task'),
    path('<int:task_id>/status/', views.task_update_status_view, name='update_status'),
    path('project/<str:project_id>/milestone/create/', views.milestone_create_view, name='create_milestone'),
    path('milestone/<int:milestone_id>/toggle/', views.milestone_toggle_view, name='toggle_milestone'),
]
