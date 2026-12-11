from django.urls import path
from . import views

app_name = 'feedback'

urlpatterns = [
    path('', views.feedback_list_view, name='list'),
    path('create/<str:project_id>/', views.feedback_create_view, name='create'),
    path('<int:feedback_id>/', views.feedback_detail_view, name='detail'),
]
