from rest_framework import serializers

from .models import Integration


class IntegrationSerializer(serializers.ModelSerializer):
    type_display = serializers.CharField(source='get_type_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    resources_count = serializers.IntegerField(source='resources.count', read_only=True)
    has_credential = serializers.BooleanField(read_only=True)

    class Meta:
        model = Integration
        fields = [
            'id',
            'tenant',
            'type',
            'type_display',
            'status',
            'status_display',
            'has_credential',
            'scopes',
            'last_sync_at',
            'last_error',
            'resources_count',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']
