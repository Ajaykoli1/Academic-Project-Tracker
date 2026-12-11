from django.urls import path
from . import views

app_name = 'queries'

urlpatterns = [
    path('', views.query_list_view, name='list'),
    path('ask/', views.query_create_view, name='create'),
    path('<str:query_id>/', views.query_detail_view, name='detail'),
]
