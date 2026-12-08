from django.contrib import admin

from .models import Integration


@admin.register(Integration)
class IntegrationAdmin(admin.ModelAdmin):
    list_display = ('type', 'tenant', 'status', 'credential_ref', 'last_sync_at')
    list_filter = ('type', 'status', 'tenant')
    search_fields = ('credential_ref', 'tenant__name')
