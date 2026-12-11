from django.contrib import admin
from .models import Project, ProjectCategory, ProjectDocument, ProjectShowcase, ProjectTeamMember, ProposalHistory

admin.site.register(ProjectCategory)
admin.site.register(ProjectTeamMember)
admin.site.register(ProposalHistory)
admin.site.register(ProjectDocument)
admin.site.register(ProjectShowcase)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('project_id', 'title', 'student', 'academic_year', 'status', 'overall_progress', 'expected_completion_date')
    list_filter = ('status', 'academic_year', 'project_type', 'showcase_approved')
    search_fields = ('project_id', 'title', 'student__full_name', 'student__enrollment_number')
