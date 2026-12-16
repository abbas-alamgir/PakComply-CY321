from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import AuditLog, Tenant, User


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = (
        'name', 'role', 'significant_flag', 'handles_children', 'handles_sensitive', 'handles_critical',
        'hosting_region',
    )
    list_filter = ('role', 'significant_flag', 'handles_children', 'handles_sensitive', 'handles_critical')
    search_fields = ('name',)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'name', 'role', 'tenant', 'mfa_enabled', 'status', 'is_staff')
    list_filter = ('role', 'status', 'mfa_enabled', 'tenant', 'is_staff')
    search_fields = ('username', 'email', 'name')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Tenant & Role Attributes', {
            'fields': ('tenant', 'name', 'role', 'mfa_enabled', 'status'),
        }),
    )


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('at', 'actor', 'action', 'object_type', 'object_id', 'tenant', 'ip')
    list_filter = ('action', 'object_type', 'tenant')
    search_fields = ('object_id', 'action')
    readonly_fields = ('id', 'tenant', 'actor', 'action', 'object_type', 'object_id', 'at', 'ip', 'details')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
