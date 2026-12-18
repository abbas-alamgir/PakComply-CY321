"""
Phase 2 API (BUILD_SPEC 12.2): evaluation, findings, mismatches, recommendations,
checklist, tasks, exceptions, documents and policy acceptance.

Roles (BUILD_SPEC 12.3): compliance data is read by admin, dpo, engineer and
auditor; employees see only their own tasks and approved policies. Admin and DPO
evaluate, edit tasks and documents, and approve. Engineers and employees update the
status of tasks assigned to them. Auditors never write (403).
"""
from __future__ import annotations

import hashlib
from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import audit
from apps.core.permissions import ADMIN, AUDITOR, DPO, EMPLOYEE, ENGINEER, AuditorReadOnly, IsTenantMember
from apps.evidence.services import UploadError, check_upload
from apps.portal.access import scope_assessments
from apps.tenancy.models import User

from . import rule_engine
from .models import (
    Assessment,
    Control,
    Document,
    Finding,
    Mismatch,
    PolicyAcceptance,
    Recommendation,
    Task,
    TestDefinition,
    TestException,
)
from .views import CompliancePermissions

LEADS = (ADMIN, DPO)
READERS = (ADMIN, DPO, ENGINEER, AUDITOR)


def _role(request) -> str:
    return getattr(request.user, 'role', '')


def _require(request, roles) -> None:
    if _role(request) not in roles:
        raise PermissionDenied('Your role does not allow this action.')


def _assessment(request, pk) -> Assessment:
    return get_object_or_404(
        scope_assessments(request.user, Assessment.objects.for_tenant(request.user.tenant_id)), pk=pk)


def _latest_assessment(request) -> Assessment | None:
    qs = scope_assessments(request.user, Assessment.objects.for_tenant(request.user.tenant_id))
    return qs.filter(findings__isnull=False).distinct().order_by('-started_at').first() or qs.order_by(
        '-started_at').first()


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------

class RecommendationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Recommendation
        fields = ['text', 'bill_reference', 'priority', 'effort', 'suggested_due_days']


class FindingSerializer(serializers.ModelSerializer):
    requirement_id = serializers.CharField(source='requirement.id')
    ref = serializers.CharField(source='requirement.ref')
    title = serializers.CharField(source='requirement.title')
    area = serializers.CharField(source='requirement.area')
    penalty_tier = serializers.CharField(source='requirement.penalty_tier')
    recommendation = serializers.SerializerMethodField()

    class Meta:
        model = Finding
        fields = ['id', 'requirement_id', 'ref', 'title', 'area', 'penalty_tier', 'status', 'impact',
                  'likelihood', 'exposure', 'risk_score', 'risk_band', 'rationale', 'mismatch',
                  'evaluated_at', 'recommendation']

    def get_recommendation(self, obj) -> dict | None:
        rec = getattr(obj, 'recommendation', None)
        return RecommendationSerializer(rec).data if rec else None


class MismatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Mismatch
        fields = ['id', 'requirement', 'question', 'claimed_value', 'observed_status', 'observed_summary',
                  'resolved_at']


class TaskSerializer(serializers.ModelSerializer):
    assignee_name = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = ['id', 'source_type', 'source_id', 'title', 'description', 'assignee', 'assignee_name',
                  'due_at', 'status', 'priority', 'external_ticket_ref', 'exception', 'created_at', 'updated_at']
        read_only_fields = ['id', 'source_type', 'source_id', 'assignee_name', 'created_at', 'updated_at']

    def get_assignee_name(self, obj) -> str:
        return (obj.assignee.name or obj.assignee.email) if obj.assignee else ''

    def validate_assignee(self, user):
        if user and user.tenant_id != self.context['request'].user.tenant_id:
            raise ValidationError('Choose someone in your organisation.')
        return user

    def validate_exception(self, exc):
        if exc and exc.tenant_id != self.context['request'].user.tenant_id:
            raise ValidationError('Unknown exception.')
        return exc

    def validate(self, attrs):
        status_ = attrs.get('status', getattr(self.instance, 'status', 'open'))
        exc = attrs.get('exception', getattr(self.instance, 'exception', None))
        if status_ == 'accepted_risk' and (exc is None or not exc.is_active()):
            raise ValidationError({'exception': ['Accepting a risk needs an approved, unexpired exception.']})
        return attrs


class TestExceptionSerializer(serializers.ModelSerializer):
    test_code = serializers.SlugRelatedField(source='test', slug_field='code',
                                             queryset=TestDefinition.objects.filter(active=True))
    active = serializers.SerializerMethodField()

    class Meta:
        model = TestException
        fields = ['id', 'test_code', 'resource_id', 'reason', 'requested_by', 'approved_by', 'approved_at',
                  'expires_at', 'active', 'created_at']
        read_only_fields = ['id', 'requested_by', 'approved_by', 'approved_at', 'active', 'created_at']

    def get_active(self, obj) -> bool:
        return obj.is_active()

    def validate_expires_at(self, value):
        now = timezone.now()
        if value <= now:
            raise ValidationError('Choose a date in the future.')
        if value > now + timedelta(days=TestException.MAX_DAYS):
            raise ValidationError('An exception can last at most 12 months.')
        return value

    def validate_reason(self, value):
        if not value.strip():
            raise ValidationError('Explain why this risk is accepted.')
        return value


class DocumentSerializer(serializers.ModelSerializer):
    accepted_by_me = serializers.SerializerMethodField()
    acceptance_count = serializers.SerializerMethodField()
    control_codes = serializers.SlugRelatedField(source='controls', slug_field='code', many=True, required=False,
                                                 queryset=Control.objects.filter(tenant__isnull=True))
    file = serializers.FileField(write_only=True, required=False)

    class Meta:
        model = Document
        fields = ['id', 'type', 'title', 'version', 'status', 'control_codes', 'approved_by', 'approved_at',
                  'file', 'file_name', 'hash', 'requires_acceptance', 'accepted_by_me', 'acceptance_count',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'status', 'approved_by', 'approved_at', 'file_name', 'hash',
                            'accepted_by_me', 'acceptance_count', 'created_at', 'updated_at']

    def get_accepted_by_me(self, obj) -> bool:
        return obj.acceptances.filter(user=self.context['request'].user).exists()

    def get_acceptance_count(self, obj) -> int:
        return obj.acceptances.count()

    def validate_file(self, upload):
        try:
            check_upload(upload)
        except UploadError as exc:
            raise ValidationError(exc.message) from exc
        return upload

    def _apply_file(self, validated):
        upload = validated.get('file')
        if upload is not None:
            h = hashlib.sha256()
            for chunk in upload.chunks():
                h.update(chunk)
            upload.seek(0)
            validated['hash'] = h.hexdigest()
            validated['file_name'] = upload.name[:255]
        return validated

    def create(self, validated):
        return super().create(self._apply_file(validated))

    def update(self, instance, validated):
        return super().update(instance, self._apply_file(validated))


# ---------------------------------------------------------------------------
# Evaluation and results
# ---------------------------------------------------------------------------

class EvaluateView(APIView):
    permission_classes = CompliancePermissions

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        assessment = _assessment(request, pk)
        if assessment.status != 'in_progress':
            return Response({'error': {'code': 'assessment_completed',
                                       'message': 'This assessment is completed and can no longer change.',
                                       'fields': {}}}, status=status.HTTP_409_CONFLICT)
        from apps.inventory.data_tests import run_data_tests
        run_data_tests(assessment.tenant)
        from apps.privacy_ops.clocks import check_clocks
        check_clocks(assessment.tenant)
        summary = rule_engine.evaluate(assessment)
        from apps.privacy_ops import system_alerts
        system_alerts.scan(assessment.tenant)
        audit.record(request, 'assessment_evaluated', obj=assessment,
                     details={'findings': summary.findings, 'failing': summary.failing})
        return Response({
            'findings': summary.findings, 'failing': summary.failing, 'mismatches': summary.mismatches,
            'tasks_created': summary.tasks_created,
            'readiness_pct': summary.readiness_pct, 'weighted_score': summary.weighted_score,
        })


class FindingListView(APIView):
    """Findings ranked by risk. ``?all=true`` includes passing requirements."""

    permission_classes = CompliancePermissions

    @extend_schema(operation_id='assessment_findings', responses=FindingSerializer(many=True))
    def get(self, request, pk):
        from apps.reporting.queries import ranked_findings
        assessment = _assessment(request, pk)
        qs = ranked_findings(request.user.tenant_id, assessment,
                             include_pass=request.query_params.get('all') == 'true')
        return Response(FindingSerializer(qs, many=True).data)


class MismatchListView(APIView):
    permission_classes = CompliancePermissions

    @extend_schema(operation_id='assessment_mismatches', responses=MismatchSerializer(many=True))
    def get(self, request, pk):
        assessment = _assessment(request, pk)
        qs = Mismatch.objects.for_tenant(request.user.tenant_id).filter(assessment=assessment)
        return Response(MismatchSerializer(qs, many=True).data)


class RecommendationListView(APIView):
    permission_classes = CompliancePermissions

    @extend_schema(operation_id='assessment_recommendations', responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        assessment = _assessment(request, pk)
        recs = (Recommendation.objects.for_tenant(request.user.tenant_id)
                .filter(finding__assessment=assessment).select_related('finding__requirement')
                .order_by('priority', '-finding__risk_score'))
        return Response([{**RecommendationSerializer(r).data, 'requirement_id': r.finding.requirement_id,
                          'risk_band': r.finding.risk_band} for r in recs])


class ChecklistView(APIView):
    """Controls grouped by area, with status, owner, due date and evidence (BUILD_SPEC 10.1)."""

    permission_classes = CompliancePermissions

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        tenant_id = request.user.tenant_id
        assessment = _latest_assessment(request)
        statuses = rule_engine.requirement_statuses(assessment) if assessment else {}
        open_tasks: dict[str, Task] = {}
        for t in (Task.objects.for_tenant(tenant_id).filter(source_type='finding', status__in=['open', 'in_progress'])
                  .select_related('assignee').order_by('due_at')):
            open_tasks.setdefault(t.source_id, t)
        controls = (Control.objects.filter(tenant__isnull=True) | Control.objects.filter(tenant_id=tenant_id))
        groups: dict[str, dict] = {}
        for c in controls.prefetch_related('requirements', 'evidence_records', 'documents').order_by('code'):
            req_ids = [r.id for r in c.requirements.all()]
            st = rule_engine.control_status(req_ids, statuses)
            if st == 'not_applicable' and statuses:
                continue
            area = c.requirements.all()[0].area if req_ids else 'governance'
            tasks = [open_tasks[r] for r in req_ids if r in open_tasks]
            due = min((t.due_at for t in tasks if t.due_at), default=None)
            owner = next((t.assignee for t in tasks if t.assignee), None)
            groups.setdefault(area, {'area': area, 'controls': []})['controls'].append({
                'code': c.code, 'name': c.name, 'type': c.type, 'status': st if statuses else 'needs_evidence',
                'requirement_ids': req_ids, 'open_tasks': len(tasks), 'due_at': due,
                'owner_name': (owner.name or owner.email) if owner else '',
                'evidence_count': sum(1 for e in c.evidence_records.all() if e.tenant_id == tenant_id),
                'document_count': sum(1 for d in c.documents.all() if d.tenant_id == tenant_id),
            })
        return Response({
            'assessment_id': str(assessment.pk) if assessment else None,
            'evaluated': bool(statuses),
            'groups': list(groups.values()),
        })


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

def _tasks_for(request):
    qs = Task.objects.for_tenant(request.user.tenant_id).select_related('assignee')
    if _role(request) == EMPLOYEE:
        qs = qs.filter(assignee=request.user)
    return qs


class TaskListView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    serializer_class = TaskSerializer

    @extend_schema(operation_id='tasks_list', responses=TaskSerializer(many=True))
    def get(self, request):
        qs = _tasks_for(request).order_by('status', 'due_at')
        if request.query_params.get('mine') == 'true':
            qs = qs.filter(assignee=request.user)
        return Response(TaskSerializer(qs, many=True).data)

    def post(self, request):
        _require(request, LEADS)
        s = TaskSerializer(data=request.data, context={'request': request})
        s.is_valid(raise_exception=True)
        task = s.save(tenant_id=request.user.tenant_id, source_type='manual')
        audit.record(request, 'task_created', obj=task)
        return Response(TaskSerializer(task).data, status=status.HTTP_201_CREATED)


class TaskDetailView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    serializer_class = TaskSerializer
    http_method_names = ['get', 'patch', 'options']

    def get(self, request, pk):
        return Response(TaskSerializer(get_object_or_404(_tasks_for(request), pk=pk)).data)

    def patch(self, request, pk):
        task = get_object_or_404(_tasks_for(request), pk=pk)
        if _role(request) not in LEADS:
            # Assignees may move their own task along, nothing else.
            if task.assignee_id != request.user.pk:
                raise PermissionDenied('Only the person assigned can update this task.')
            if set(request.data) - {'status'} or request.data.get('status') == 'accepted_risk':
                raise PermissionDenied('You can only change the status of your task.')
        before = task.status
        s = TaskSerializer(task, data=request.data, partial=True, context={'request': request})
        s.is_valid(raise_exception=True)
        task = s.save()
        audit.record(request, 'task_updated', obj=task, details={'status': [before, task.status]})
        return Response(TaskSerializer(task).data)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class ExceptionListView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    serializer_class = TestExceptionSerializer

    @extend_schema(operation_id='exceptions_list', responses=TestExceptionSerializer(many=True))
    def get(self, request):
        _require(request, READERS)
        qs = TestException.objects.for_tenant(request.user.tenant_id).select_related('test').order_by('-created_at')
        return Response(TestExceptionSerializer(qs, many=True).data)

    def post(self, request):
        _require(request, (ADMIN, DPO, ENGINEER))
        s = TestExceptionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        exc = s.save(tenant_id=request.user.tenant_id, requested_by=request.user)
        audit.record(request, 'exception_requested', obj=exc, details={'test': exc.test.code})
        return Response(TestExceptionSerializer(exc).data, status=status.HTTP_201_CREATED)


class ExceptionApproveView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    serializer_class = TestExceptionSerializer

    @extend_schema(request=None)
    def post(self, request, pk):
        _require(request, LEADS)
        exc = get_object_or_404(TestException.objects.for_tenant(request.user.tenant_id), pk=pk)
        if exc.requested_by_id == request.user.pk:
            raise PermissionDenied('Someone other than the requester must approve an exception.')
        if exc.approved_at:
            raise ValidationError({'approved_at': ['This exception is already approved.']})
        if exc.expires_at <= timezone.now():
            raise ValidationError({'expires_at': ['This exception has already expired.']})
        exc.approved_by, exc.approved_at = request.user, timezone.now()
        exc.save(update_fields=['approved_by', 'approved_at'])
        audit.record(request, 'exception_approved', obj=exc)
        return Response(TestExceptionSerializer(exc).data)


# ---------------------------------------------------------------------------
# Documents and policy acceptance
# ---------------------------------------------------------------------------

def _documents_for(request):
    qs = Document.objects.for_tenant(request.user.tenant_id).prefetch_related('controls', 'acceptances')
    if _role(request) == EMPLOYEE:
        qs = qs.filter(status='approved', requires_acceptance=True)
    return qs


class DocumentListView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    serializer_class = DocumentSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(operation_id='documents_list', responses=DocumentSerializer(many=True))
    def get(self, request):
        return Response(DocumentSerializer(_documents_for(request), many=True, context={'request': request}).data)

    def post(self, request):
        _require(request, LEADS)
        s = DocumentSerializer(data=request.data, context={'request': request})
        s.is_valid(raise_exception=True)
        doc = s.save(tenant_id=request.user.tenant_id, created_by=request.user)
        audit.record(request, 'document_created', obj=doc)
        return Response(DocumentSerializer(doc, context={'request': request}).data, status=status.HTTP_201_CREATED)


class DocumentDetailView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    serializer_class = DocumentSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, pk):
        doc = get_object_or_404(_documents_for(request), pk=pk)
        return Response(DocumentSerializer(doc, context={'request': request}).data)

    def patch(self, request, pk):
        _require(request, LEADS)
        doc = get_object_or_404(_documents_for(request), pk=pk)
        if doc.status != 'draft':
            raise ValidationError({'status': ['Only a draft can be edited. Add a new version instead.']})
        s = DocumentSerializer(doc, data=request.data, partial=True, context={'request': request})
        s.is_valid(raise_exception=True)
        doc = s.save()
        audit.record(request, 'document_updated', obj=doc)
        return Response(DocumentSerializer(doc, context={'request': request}).data)

    def delete(self, request, pk):
        _require(request, LEADS)
        doc = get_object_or_404(_documents_for(request), pk=pk)
        if doc.status != 'draft':
            raise ValidationError({'status': ['Approved documents are retired, not deleted.']})
        audit.record(request, 'document_deleted', obj=doc)
        doc.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DocumentApproveView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    serializer_class = DocumentSerializer

    @extend_schema(request=None)
    def post(self, request, pk):
        _require(request, LEADS)
        doc = get_object_or_404(_documents_for(request), pk=pk)
        if doc.status != 'draft':
            raise ValidationError({'status': ['Only a draft can be approved.']})
        doc.status, doc.approved_by, doc.approved_at = 'approved', request.user, timezone.now()
        doc.save(update_fields=['status', 'approved_by', 'approved_at', 'updated_at'])
        audit.record(request, 'document_approved', obj=doc)
        return Response(DocumentSerializer(doc, context={'request': request}).data)


class DocumentAcceptView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    serializer_class = DocumentSerializer

    @extend_schema(request=None)
    @transaction.atomic
    def post(self, request, pk):
        doc = get_object_or_404(_documents_for(request), pk=pk)
        if doc.status != 'approved' or not doc.requires_acceptance:
            raise ValidationError({'status': ['This document does not need to be accepted.']})
        _, created = PolicyAcceptance.objects.get_or_create(
            tenant_id=request.user.tenant_id, document=doc, user=User.objects.get(pk=request.user.pk),
        )
        if created:
            audit.record(request, 'document_accepted', obj=doc)
        return Response(DocumentSerializer(doc, context={'request': request}).data)
