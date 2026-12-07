from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import (
    Tenant,
    User,
    AuditLog,
    Integration,
    Resource,
    ResourceSnapshot,
    Person,
    Device,
    DataStore,
    Framework,
    Requirement,
    Control,
    TestDefinition,
    TestResult,
    Task,
    Evidence,
)


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ('name', 'role', 'significant_flag', 'handles_children', 'handles_sensitive', 'handles_critical', 'hosting_region')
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


@admin.register(Integration)
class IntegrationAdmin(admin.ModelAdmin):
    list_display = ('type', 'tenant', 'status', 'credential_ref', 'last_sync_at')
    list_filter = ('type', 'status', 'tenant')
    search_fields = ('credential_ref', 'tenant__name')


@admin.register(Resource)
class ResourceAdmin(admin.ModelAdmin):
    list_display = ('name', 'type', 'tenant', 'region', 'owner_user_id', 'last_seen')
    list_filter = ('type', 'region', 'tenant')
    search_fields = ('name', 'external_id')


@admin.register(ResourceSnapshot)
class ResourceSnapshotAdmin(admin.ModelAdmin):
    list_display = ('resource', 'taken_at', 'state_hash')
    search_fields = ('state_hash', 'resource__name')
    readonly_fields = ('id', 'resource', 'taken_at', 'state_hash', 'state_json')

    def has_add_permission(self, request):
        return False


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'tenant', 'employment_status', 'training_status')
    list_filter = ('employment_status', 'training_status', 'tenant')
    search_fields = ('name', 'email')


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ('hostname', 'tenant', 'os', 'disk_encrypted', 'screen_lock', 'agent_last_check')
    list_filter = ('os', 'disk_encrypted', 'screen_lock', 'tenant')
    search_fields = ('hostname', 'serial_number')


@admin.register(DataStore)
class DataStoreAdmin(admin.ModelAdmin):
    list_display = ('name', 'tenant', 'region', 'in_pakistan', 'encrypted_at_rest', 'classification_status')
    list_filter = ('classification_status', 'in_pakistan', 'encrypted_at_rest', 'tenant')
    search_fields = ('name', 'region')


@admin.register(Framework)
class FrameworkAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'version', 'status', 'effective_date')
    list_filter = ('status',)
    search_fields = ('code', 'name')


@admin.register(Requirement)
class RequirementAdmin(admin.ModelAdmin):
    list_display = ('id', 'framework', 'ref', 'title', 'area', 'severity', 'applies_to', 'deadline_spec', 'commission_defined')
    list_filter = ('framework', 'area', 'severity', 'applies_to', 'commission_defined')
    search_fields = ('id', 'ref', 'title', 'summary')


@admin.register(Control)
class ControlAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'tenant', 'type', 'status', 'owner')
    list_filter = ('type', 'status', 'tenant')
    search_fields = ('code', 'name', 'description')


@admin.register(TestDefinition)
class TestDefinitionAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'kind', 'target_type', 'schedule', 'severity', 'version')
    list_filter = ('kind', 'severity', 'schedule')
    search_fields = ('code', 'name', 'logic_ref')


@admin.register(TestResult)
class TestResultAdmin(admin.ModelAdmin):
    list_display = ('test', 'tenant', 'resource_id', 'status', 'evaluated_at', 'framework_version')
    list_filter = ('status', 'tenant', 'test')
    search_fields = ('resource_id',)


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'tenant', 'status', 'priority', 'assignee', 'due_at')
    list_filter = ('status', 'priority', 'tenant')
    search_fields = ('title', 'description', 'external_ticket_ref')


@admin.register(Evidence)
class EvidenceAdmin(admin.ModelAdmin):
    list_display = ('file_name', 'tenant', 'control', 'source', 'captured_at', 'hash', 'retention_until')
    list_filter = ('source', 'tenant')
    search_fields = ('file_name', 'hash', 'document_id')
    readonly_fields = ('id', 'tenant', 'control', 'source', 'test_result', 'document_id', 'file', 'file_name', 'file_size', 'mime_type', 'captured_at', 'hash', 'retention_until')

    def has_delete_permission(self, request, obj=None):
        return False
