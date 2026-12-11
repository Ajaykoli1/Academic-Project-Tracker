from django.contrib import admin
from .models import EvaluationAudit, ProjectEvaluation

admin.site.register(ProjectEvaluation)
admin.site.register(EvaluationAudit)
