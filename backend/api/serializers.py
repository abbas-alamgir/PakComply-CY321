from rest_framework import serializers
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


class IntegrationSerializer(serializers.ModelSerializer):
    type_display = serializers.CharField(source='get_type_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    resources_count = serializers.IntegerField(source='resources.count', read_only=True)

    class Meta:
        model = Integration
        fields = [
            'id',
            'tenant',
            'type',
            'type_display',
            'status',
            'status_display',
            'credential_ref',
            'scopes',
            'last_sync_at',
            'last_error',
            'resources_count',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class ResourceSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResourceSnapshot
        fields = [
            'id',
            'resource',
            'taken_at',
            'state_hash',
            'state_json',
        ]
        read_only_fields = ['id', 'taken_at', 'state_hash']


class ResourceSerializer(serializers.ModelSerializer):
    integration_type = serializers.ReadOnlyField(source='integration.type')
    snapshots_count = serializers.IntegerField(source='snapshots.count', read_only=True)

    class Meta:
        model = Resource
        fields = [
            'id',
            'tenant',
            'integration',
            'integration_type',
            'type',
            'external_id',
            'name',
            'owner_user_id',
            'region',
            'tags',
            'state_json',
            'first_seen',
            'last_seen',
            'snapshots_count',
        ]
        read_only_fields = ['id', 'first_seen', 'last_seen']


class PersonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Person
        fields = [
            'id',
            'tenant',
            'user',
            'name',
            'email',
            'employment_status',
            'start_date',
            'end_date',
            'training_status',
            'background_check_doc_id',
        ]
        read_only_fields = ['id']


class DeviceSerializer(serializers.ModelSerializer):
    person_name = serializers.ReadOnlyField(source='person.name')

    class Meta:
        model = Device
        fields = [
            'id',
            'tenant',
            'person',
            'person_name',
            'serial_number',
            'hostname',
            'os',
            'os_version',
            'disk_encrypted',
            'screen_lock',
            'agent_last_check',
        ]
        read_only_fields = ['id']


class DataStoreSerializer(serializers.ModelSerializer):
    resource_name = serializers.ReadOnlyField(source='resource.name')

    class Meta:
        model = DataStore
        fields = [
            'id',
            'tenant',
            'resource',
            'resource_name',
            'name',
            'region',
            'in_pakistan',
            'encrypted_at_rest',
            'classification_status',
        ]
        read_only_fields = ['id']


class FrameworkSerializer(serializers.ModelSerializer):
    requirements_count = serializers.IntegerField(source='requirements.count', read_only=True)

    class Meta:
        model = Framework
        fields = [
            'id',
            'tenant',
            'code',
            'name',
            'version',
            'status',
            'source_url',
            'effective_date',
            'requirements_count',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class RequirementSerializer(serializers.ModelSerializer):
    framework_code = serializers.ReadOnlyField(source='framework.code')

    class Meta:
        model = Requirement
        fields = [
            'id',
            'framework',
            'framework_code',
            'tenant',
            'ref',
            'section',
            'title',
            'summary',
            'applies_to',
            'condition_expr',
            'deadline_spec',
            'penalty_spec',
            'commission_defined',
            'severity',
            'area',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at']


class ControlSerializer(serializers.ModelSerializer):
    requirements_list = RequirementSerializer(source='requirements', many=True, read_only=True)

    class Meta:
        model = Control
        fields = [
            'id',
            'tenant',
            'code',
            'name',
            'description',
            'type',
            'owner',
            'status',
            'requirements',
            'requirements_list',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class TestDefinitionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestDefinition
        fields = [
            'id',
            'code',
            'name',
            'kind',
            'target_type',
            'logic_ref',
            'schedule',
            'severity',
            'remediation_text',
            'version',
            'controls',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class TestResultSerializer(serializers.ModelSerializer):
    test_code = serializers.ReadOnlyField(source='test.code')
    test_name = serializers.ReadOnlyField(source='test.name')

    class Meta:
        model = TestResult
        fields = [
            'id',
            'tenant',
            'test',
            'test_code',
            'test_name',
            'resource_id',
            'status',
            'evaluated_at',
            'detail_json',
            'snapshot_id',
            'framework_version',
        ]
        read_only_fields = ['id', 'evaluated_at']


class TaskSerializer(serializers.ModelSerializer):
    assignee_name = serializers.ReadOnlyField(source='assignee.name')

    class Meta:
        model = Task
        fields = [
            'id',
            'tenant',
            'source_type',
            'source_id',
            'title',
            'description',
            'assignee',
            'assignee_name',
            'due_at',
            'status',
            'priority',
            'external_ticket_ref',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class EvidenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Evidence
        fields = [
            'id',
            'tenant',
            'control',
            'source',
            'test_result',
            'document_id',
            'file',
            'file_name',
            'file_size',
            'mime_type',
            'captured_at',
            'hash',
            'retention_until',
        ]
        read_only_fields = ['id', 'captured_at', 'hash', 'file_size']
