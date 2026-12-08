from rest_framework import serializers

from .models import Tenant, User, AuditLog


class TenantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = [
            'id',
            'name',
            'role',
            'significant_flag',
            'handles_children',
            'handles_sensitive',
            'handles_critical',
            'sends_data_abroad',
            'uses_automated_decisions',
            'processes_biometric_data',
            'hosting_region',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id',
            'tenant',
            'username',
            'email',
            'name',
            'role',
            'mfa_enabled',
            'status',
            'is_active',
        ]
        read_only_fields = ['id']


class AuditLogSerializer(serializers.ModelSerializer):
    actor_username = serializers.ReadOnlyField(source='actor.username')

    class Meta:
        model = AuditLog
        fields = [
            'id',
            'tenant',
            'actor',
            'actor_username',
            'action',
            'object_type',
            'object_id',
            'at',
            'ip',
            'details',
        ]
        read_only_fields = ['id', 'at']
