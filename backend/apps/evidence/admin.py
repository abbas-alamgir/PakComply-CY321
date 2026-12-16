from django.contrib import admin

from .models import Evidence


@admin.register(Evidence)
class EvidenceAdmin(admin.ModelAdmin):
    list_display = ('file_name', 'tenant', 'control', 'source', 'captured_at', 'hash', 'retention_until')
    list_filter = ('source', 'tenant')
    search_fields = ('file_name', 'hash', 'document_id')
    readonly_fields = (
        'id', 'tenant', 'control', 'source', 'test_result', 'document_id', 'file', 'file_name',
        'file_size', 'mime_type', 'captured_at', 'hash', 'retention_until',
    )

    def has_delete_permission(self, request, obj=None):
        return False
