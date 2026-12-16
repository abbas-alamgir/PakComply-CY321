from django.contrib import admin

from .models import Integration


@admin.register(Integration)
class IntegrationAdmin(admin.ModelAdmin):
    list_display = ('type', 'tenant', 'status', 'last_sync_at')
    exclude = ('credential_enc',)
    list_filter = ('type', 'status', 'tenant')
    search_fields = ('tenant__name',)
