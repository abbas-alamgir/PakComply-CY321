from rest_framework import serializers

from .models import Framework, Requirement, Control, TestDefinition, TestResult, Task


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
