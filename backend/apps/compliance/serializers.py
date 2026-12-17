from rest_framework import serializers

from apps.tenancy.models import Tenant

from .models import Answer, Assessment, Control, Framework, Question, Requirement, Task, TestDefinition, TestResult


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
            'plain_text',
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


# -----------------------------------------------------------------------------
# Phase 1: scoping, rulebook, assessments, questionnaire
# -----------------------------------------------------------------------------

SCOPE_FIELDS = [
    'pakistan_presence', 'personal_use_only', 'role', 'handles_children', 'handles_sensitive',
    'handles_critical', 'sends_data_abroad', 'uses_automated_decisions', 'processes_biometric_data',
    'significant_flag', 'approx_data_subjects',
]


class ScopeSerializer(serializers.ModelSerializer):
    """The onboarding answers (BUILD_SPEC 8.1). ``in_scope`` is derived, never set directly."""

    class Meta:
        model = Tenant
        fields = [*SCOPE_FIELDS, 'in_scope', 'onboarded_at']
        read_only_fields = ['in_scope', 'onboarded_at']
        extra_kwargs = {
            'approx_data_subjects': {'required': True, 'allow_blank': False},
            'pakistan_presence': {'required': True},
            'role': {'required': True},
        }


class RuleSerializer(serializers.ModelSerializer):
    applicable = serializers.SerializerMethodField()
    question_codes = serializers.SerializerMethodField()
    control_codes = serializers.SerializerMethodField()

    class Meta:
        model = Requirement
        fields = [
            'id', 'ref', 'section', 'title', 'plain_text', 'applies_to', 'condition_expr', 'check_types',
            'deadline_spec', 'penalty_tier', 'penalty_amount_usd', 'commission_defined', 'area', 'order',
            'verified', 'verified_by', 'verified_at', 'legal_review_note', 'applicable',
            'question_codes', 'control_codes',
        ]

    def get_applicable(self, obj) -> bool | None:
        tenant = self.context.get('tenant')
        return obj.is_applicable_to_tenant(tenant) if tenant is not None else None

    def get_question_codes(self, obj) -> list[str]:
        return [q.code for q in obj.questions.all() if q.active]

    def get_control_codes(self, obj) -> list[str]:
        return [c.code for c in obj.controls.all() if c.tenant_id is None]


class RuleSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Requirement
        fields = ['id', 'ref', 'title', 'area', 'applies_to', 'penalty_tier', 'commission_defined', 'verified']


class AssessmentSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Assessment
        fields = ['id', 'framework_version', 'status', 'started_at', 'completed_at', 'readiness_pct',
                  'weighted_score', 'scope_snapshot_json', 'created_by_name']
        read_only_fields = fields

    def get_created_by_name(self, obj) -> str:
        return (obj.created_by.name or obj.created_by.email) if obj.created_by else ''


class AnswerSerializer(serializers.ModelSerializer):
    answered_by_name = serializers.SerializerMethodField()
    result_status = serializers.SerializerMethodField()

    class Meta:
        model = Answer
        fields = ['value', 'comment', 'answered_at', 'answered_by_name', 'result_status']

    def get_answered_by_name(self, obj) -> str:
        return (obj.answered_by.name or obj.answered_by.email) if obj.answered_by else ''

    def get_result_status(self, obj) -> str:
        return self.context['results'].get(obj.question_id, '')


class QuestionSerializer(serializers.ModelSerializer):
    requirements = RuleSummarySerializer(many=True, read_only=True)
    answer = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = ['code', 'group', 'order', 'text_en', 'text_ur', 'help_text_en', 'help_text_ur', 'answer_type',
                  'choices', 'evidence_required', 'auto_check_test_code', 'requirements', 'answer']

    def get_answer(self, obj) -> dict | None:
        answer = self.context['answers'].get(obj.code)
        return AnswerSerializer(answer, context=self.context).data if answer else None


class AnswerInputSerializer(serializers.Serializer):
    value = serializers.CharField(max_length=2000, allow_blank=True, trim_whitespace=False)
    comment = serializers.CharField(max_length=2000, allow_blank=True, required=False, default='')
