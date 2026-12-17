from django.contrib import admin

from .models import Control, Framework, Requirement, Task, TestDefinition, TestResult


@admin.register(Framework)
class FrameworkAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'version', 'status', 'effective_date')
    list_filter = ('status',)
    search_fields = ('code', 'name')


@admin.register(Requirement)
class RequirementAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'framework', 'ref', 'title', 'area', 'severity', 'applies_to', 'deadline_spec', 'commission_defined',
    )
    list_filter = ('framework', 'area', 'severity', 'applies_to', 'commission_defined')
    search_fields = ('id', 'ref', 'title', 'plain_text')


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
