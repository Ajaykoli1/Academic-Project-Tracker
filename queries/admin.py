from django.contrib import admin
from .models import QueryMessage, StudentQuery

admin.site.register(StudentQuery)
admin.site.register(QueryMessage)
