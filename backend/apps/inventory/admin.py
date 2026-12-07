from django.contrib import admin

from .models import ResourceSnapshot, Resource, Person, Device, DataStore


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
