from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import AdminProfile, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'role', 'approval_status', 'is_active', 'date_joined')
    list_filter = ('role', 'approval_status', 'is_active', 'is_superuser')
    search_fields = ('username', 'email', 'first_name', 'last_name')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Role & Approval', {
            'fields': ('role', 'approval_status', 'mobile_number', 'profile_picture', 'rejection_reason')
        }),
    )


@admin.register(AdminProfile)
class AdminProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'employee_id', 'designation', 'department')
    search_fields = ('user__username', 'user__email', 'employee_id')
