from django.urls import path
from . import views

app_name = 'progress'

urlpatterns = [
    path('', views.progress_list_view, name='my_progress'),
    path('all/', views.progress_list_view, name='all_progress'),
    path('project/<str:project_id>/', views.progress_list_view, name='project_progress'),
    path('add/<str:project_id>/', views.progress_add_view, name='add_progress'),
    path('edit/<int:update_id>/', views.progress_edit_view, name='edit_progress'),
    path('<int:update_id>/comment/', views.admin_progress_comment_view, name='admin_comment'),
]
