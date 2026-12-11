from django.contrib import admin
from .models import ProgressHistory, ProgressUpdate

admin.site.register(ProgressUpdate)
admin.site.register(ProgressHistory)
