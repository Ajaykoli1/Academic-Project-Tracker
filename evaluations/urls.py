from django.urls import path
from . import views

app_name = 'evaluations'

urlpatterns = [
    path('', views.evaluation_list_view, name='list'),
    path('project/<str:project_id>/', views.evaluation_manage_view, name='manage'),
]
