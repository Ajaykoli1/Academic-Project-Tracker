from django.contrib import admin
from .models import AcademicYear, Department, FacultyMentor, Section, StudentProfile

admin.site.register(AcademicYear)
admin.site.register(Department)
admin.site.register(Section)
admin.site.register(FacultyMentor)


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ('enrollment_number', 'full_name', 'academic_year', 'department', 'display_section', 'assigned_mentor')
    list_filter = ('academic_year', 'department', 'semester')
    search_fields = ('enrollment_number', 'full_name', 'user__email')
