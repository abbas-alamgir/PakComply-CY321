"""
Phase 1 API: scoping, applicable rules, the rulebook, assessments and the
questionnaire (BUILD_SPEC Sections 8.1, 8.2 and 12.2).

Roles (BUILD_SPEC 12.3):
* read compliance data: admin, dpo, engineer, auditor (employees: no);
* answer the scoping questions and the questionnaire: admin, dpo;
* the rulebook itself (the law, not tenant data): every member.
Auditors are read-only everywhere (403 on any write).
"""
from __future__ import annotations

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import audit
from apps.core.permissions import ADMIN, AUDITOR, DPO, ENGINEER, AuditorReadOnly, IsTenantMember, role_required
from apps.portal.access import scope_assessments
from apps.tenancy.models import Tenant

from . import questionnaire
from .models import Answer, Assessment, Control, Framework, Question, Requirement, TestResult
from .questionnaire import QuestionnaireError
from .serializers import (
    SCOPE_FIELDS,
    AnswerInputSerializer,
    AssessmentSerializer,
    QuestionSerializer,
    RuleSerializer,
    RuleSummarySerializer,
    ScopeSerializer,
)

COMPLIANCE_READERS = (ADMIN, DPO, ENGINEER, AUDITOR)
CompliancePermissions = [IsTenantMember, AuditorReadOnly, role_required(ADMIN, DPO, read_roles=COMPLIANCE_READERS)]


class ReadOnly(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS


def _error(exc: QuestionnaireError, http_status: int = status.HTTP_400_BAD_REQUEST) -> Response:
    fields = {exc.field: [exc.message]} if exc.field else {}
    conflict = {'assessment_in_progress', 'assessment_completed'}
    if exc.code in conflict:
        http_status = status.HTTP_409_CONFLICT
    return Response({'error': {'code': exc.code, 'message': exc.message, 'fields': fields}}, status=http_status)


def _framework_or_none() -> Framework | None:
    return Framework.objects.filter(code=questionnaire.FRAMEWORK_CODE).first()


def _rules_queryset(framework: Framework):
    return (
        Requirement.objects.filter(framework=framework, active=True)
        .prefetch_related(
            Prefetch('questions', queryset=Question.objects.only('code', 'active')),
            Prefetch('controls', queryset=Control.objects.filter(tenant__isnull=True).only('code', 'tenant')),
        )
        .order_by('order', 'id')
    )


# ---------------------------------------------------------------------------
# Scoping
# ---------------------------------------------------------------------------

class ScopeView(APIView):
    """The organisation's scoping answers. Saving them re-runs scoping and is audited."""

    permission_classes = CompliancePermissions
    serializer_class = ScopeSerializer

    def get(self, request):
        tenant = Tenant.objects.get(pk=request.user.tenant_id)
        return Response(ScopeSerializer(tenant).data)

    def put(self, request):
        tenant = Tenant.objects.get(pk=request.user.tenant_id)
        before = {f: getattr(tenant, f) for f in SCOPE_FIELDS}
        serializer = ScopeSerializer(tenant, data=request.data)
        serializer.is_valid(raise_exception=True)
        tenant = serializer.save()
        tenant.in_scope = tenant.pakistan_presence != 'none' and not tenant.personal_use_only
        first_time = tenant.onboarded_at is None
        if first_time:
            tenant.onboarded_at = timezone.now()
        tenant.save(update_fields=['in_scope', 'onboarded_at', 'updated_at'])
        changes = {f: [before[f], getattr(tenant, f)] for f in SCOPE_FIELDS if before[f] != getattr(tenant, f)}
        if changes or first_time:
            audit.record(request, 'scope_updated', obj=tenant, details={'changes': changes, 'first_time': first_time})
        return Response(ScopeSerializer(tenant).data)


class ApplicableRulesView(APIView):
    """The rules that apply to the organisation, from its scoping answers."""

    permission_classes = CompliancePermissions

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        tenant = Tenant.objects.get(pk=request.user.tenant_id)
        framework = _framework_or_none()
        if framework is None:
            return _error(QuestionnaireError('The rulebook has not been loaded.', code='rulebook_not_loaded'),
                          status.HTTP_503_SERVICE_UNAVAILABLE)
        rules = list(_rules_queryset(framework))
        applicable = [r for r in rules if r.is_applicable_to_tenant(tenant)]
        labels = dict(Requirement.AREA_CHOICES)
        by_area: dict[str, int] = {}
        for r in applicable:
            by_area[r.area] = by_area.get(r.area, 0) + 1
        reason = ''
        if not tenant.in_scope:
            reason = 'personal_use_only' if tenant.personal_use_only else 'no_pakistan_link'
        return Response({
            'framework_version': framework.version,
            'in_scope': tenant.in_scope,
            'out_of_scope_reason': reason,
            'onboarded': tenant.onboarded_at is not None,
            'total_rules': len(rules),
            'applicable_count': len(applicable),
            'by_area': [{'area': a, 'label': labels.get(a, a), 'count': n} for a, n in by_area.items()],
            'rules': RuleSummarySerializer(applicable, many=True).data,
        })


# ---------------------------------------------------------------------------
# Rulebook
# ---------------------------------------------------------------------------

class RulebookView(APIView):
    """Framework version, definitions and drafting notes."""

    permission_classes = [IsTenantMember, ReadOnly]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        framework = _framework_or_none()
        if framework is None:
            return _error(QuestionnaireError('The rulebook has not been loaded.', code='rulebook_not_loaded'),
                          status.HTTP_503_SERVICE_UNAVAILABLE)
        rules = Requirement.objects.filter(framework=framework, active=True)
        return Response({
            'code': framework.code,
            'name': framework.name,
            'name_ur': framework.name_ur,
            'version': framework.version,
            'status': framework.status,
            'effective_date': framework.effective_date,
            'loaded_at': framework.loaded_at,
            'rule_count': rules.count(),
            'verified_count': rules.filter(verified=True).count(),
            'definitions': framework.definitions_json,
            'drafting_notes': framework.drafting_notes_json,
        })


class RuleListView(APIView):
    permission_classes = [IsTenantMember, ReadOnly]
    serializer_class = RuleSerializer

    @extend_schema(
        operation_id='rules_list',
        responses=RuleSerializer(many=True),
        parameters=[
            OpenApiParameter('area', str, description='Only rules in this area.'),
            OpenApiParameter('applicable', bool, description='true: only rules that apply to your organisation.'),
        ],
    )
    def get(self, request):
        framework = _framework_or_none()
        if framework is None:
            return Response([])
        tenant = Tenant.objects.get(pk=request.user.tenant_id)
        rules = _rules_queryset(framework)
        area = request.query_params.get('area')
        if area:
            rules = rules.filter(area=area)
        rules = list(rules)
        if request.query_params.get('applicable') == 'true':
            rules = [r for r in rules if r.is_applicable_to_tenant(tenant)]
        return Response(RuleSerializer(rules, many=True, context={'tenant': tenant}).data)


class RuleDetailView(APIView):
    permission_classes = [IsTenantMember, ReadOnly]
    serializer_class = RuleSerializer

    def get(self, request, rule_id: str):
        framework = _framework_or_none()
        rule = get_object_or_404(_rules_queryset(framework) if framework else Requirement.objects.none(), id=rule_id)
        tenant = Tenant.objects.get(pk=request.user.tenant_id)
        return Response(RuleSerializer(rule, context={'tenant': tenant}).data)


# ---------------------------------------------------------------------------
# Assessments and questionnaire
# ---------------------------------------------------------------------------

def _assessment(request, pk) -> Assessment:
    # Another tenant's assessment ID is a 404, never a 403 (AGENTS.md rule 3).
    return get_object_or_404(
        scope_assessments(request.user, Assessment.objects.for_tenant(request.user.tenant_id)), pk=pk)


def _questionnaire_payload(assessment: Assessment, only: Question | None = None) -> dict:
    tenant = assessment.tenant
    questions = questionnaire.applicable_questions(tenant, assessment.framework)
    answers = {a.question_id: a for a in Answer.objects.for_tenant(tenant).filter(assessment=assessment)
               .select_related('answered_by')}
    results = dict(
        TestResult.objects.for_tenant(tenant).filter(assessment=assessment, source='questionnaire')
        .values_list('test__code', 'status')
    )
    context = {'answers': answers, 'results': results}
    payload = {'progress': questionnaire.progress(questions, answers)}
    if only is not None:
        payload['question'] = QuestionSerializer(only, context=context).data
        return payload
    labels = dict(Question.GROUP_CHOICES)
    groups: dict[str, dict] = {}
    for q in questions:
        groups.setdefault(q.group, {'group': q.group, 'label': labels[q.group], 'questions': []})
    for q, data in zip(questions, QuestionSerializer(questions, many=True, context=context).data, strict=True):
        groups[q.group]['questions'].append(data)
    payload['groups'] = list(groups.values())
    return payload


class AssessmentListView(APIView):
    """GET: the organisation's assessments, newest first. POST: start a new one."""

    permission_classes = CompliancePermissions
    serializer_class = AssessmentSerializer

    @extend_schema(operation_id='assessments_list', responses=AssessmentSerializer(many=True))
    def get(self, request):
        assessments = scope_assessments(
            request.user, Assessment.objects.for_tenant(request.user.tenant_id)).select_related("created_by")
        return Response(AssessmentSerializer(assessments, many=True).data)

    @extend_schema(request=None, responses={201: AssessmentSerializer})
    def post(self, request):
        tenant = Tenant.objects.get(pk=request.user.tenant_id)
        try:
            assessment = questionnaire.start_assessment(tenant, request.user)
        except QuestionnaireError as exc:
            return _error(exc)
        audit.record(request, 'assessment_started', obj=assessment,
                     details={'framework_version': assessment.framework_version})
        return Response(AssessmentSerializer(assessment).data, status=status.HTTP_201_CREATED)


class AssessmentDetailView(APIView):
    permission_classes = CompliancePermissions
    serializer_class = AssessmentSerializer

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        assessment = _assessment(request, pk)
        data = AssessmentSerializer(assessment).data
        data['progress'] = _questionnaire_payload(assessment)['progress']
        return Response(data)


class AssessmentCompleteView(APIView):
    permission_classes = CompliancePermissions
    serializer_class = AssessmentSerializer

    @extend_schema(request=None)
    def post(self, request, pk):
        assessment = _assessment(request, pk)
        try:
            questionnaire.complete_assessment(assessment)
        except QuestionnaireError as exc:
            return _error(exc)
        audit.record(request, 'assessment_completed', obj=assessment)
        return Response(AssessmentSerializer(assessment).data)


class AssessmentQuestionsView(APIView):
    """The questions that apply to the organisation, grouped, with saved answers and progress."""

    permission_classes = CompliancePermissions

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        return Response(_questionnaire_payload(_assessment(request, pk)))


class AnswerView(APIView):
    """Save one answer. Answers save as the user goes."""

    permission_classes = CompliancePermissions
    serializer_class = AnswerInputSerializer
    http_method_names = ['put', 'options']

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def put(self, request, pk, question_code: str):
        assessment = _assessment(request, pk)
        question = get_object_or_404(Question.objects.filter(active=True), code=question_code)
        serializer = AnswerInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            answer = questionnaire.save_answer(
                assessment, question, serializer.validated_data['value'],
                serializer.validated_data.get('comment', ''), request.user,
            )
        except QuestionnaireError as exc:
            if exc.code in {'question_not_found', 'question_not_applicable'}:
                return _error(exc, status.HTTP_404_NOT_FOUND)
            return _error(exc)
        audit.record(request, 'answer_saved', obj=answer,
                     details={'assessment': str(assessment.pk), 'question': question.code, 'value': answer.value})
        return Response(_questionnaire_payload(assessment, only=question))
