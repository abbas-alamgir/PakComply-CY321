"""
Evidence vault API (BUILD_SPEC 10.1, 12.2). Evidence is write-once: there is no
update or delete route (405), and the model refuses both.

* POST /evidence             multipart upload; admin, dpo, engineer, or an employee for a task assigned to them
* GET  /evidence             list; readers, or an employee's own task evidence
* GET  /evidence/{id}/download   a link valid for 5 minutes
* GET  /evidence/{id}/file?token=   the file itself (signed, same user, same tenant)

Attaching evidence to a questionnaire answer re-scores that answer, so a "yes"
that was ``needs_evidence`` becomes ``pass``.
"""
from __future__ import annotations

from django.core import signing
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.compliance import questionnaire
from apps.compliance.models import Answer, Assessment, Control, Requirement, Task
from apps.core import audit
from apps.core.permissions import ADMIN, AUDITOR, DPO, EMPLOYEE, ENGINEER, AuditorReadOnly, IsTenantMember

from .models import Evidence
from .services import UploadError, check_upload, retention_until

LINK_SECONDS = 300
SALT = 'pakcomply.evidence.download'
UPLOADERS = (ADMIN, DPO, ENGINEER)
READERS = (ADMIN, DPO, ENGINEER, AUDITOR)


class EvidenceSerializer(serializers.ModelSerializer):
    control_code = serializers.CharField(source='control.code', default='', read_only=True)
    uploaded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Evidence
        fields = ['id', 'title', 'file_name', 'file_size', 'mime_type', 'hash', 'captured_at', 'retention_until',
                  'source', 'control_code', 'requirement', 'assessment', 'task', 'uploaded_by_name']
        read_only_fields = fields

    def get_uploaded_by_name(self, obj) -> str:
        return (obj.uploaded_by.name or obj.uploaded_by.email) if obj.uploaded_by else ''


class EvidenceUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    title = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')
    control_code = serializers.CharField(required=False, allow_blank=True, default='')
    requirement_id = serializers.CharField(required=False, allow_blank=True, default='')
    assessment_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    question_code = serializers.CharField(required=False, allow_blank=True, default='')
    task_id = serializers.UUIDField(required=False, allow_null=True, default=None)


def _visible(request):
    qs = Evidence.objects.for_tenant(request.user.tenant_id).select_related('control', 'uploaded_by')
    role = getattr(request.user, 'role', '')
    if role == EMPLOYEE:
        return qs.filter(task__assignee=request.user)
    if role not in READERS:
        return qs.none()
    return qs


class EvidenceListView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    parser_classes = [MultiPartParser, FormParser]
    serializer_class = EvidenceSerializer

    @extend_schema(operation_id='evidence_list', responses=EvidenceSerializer(many=True))
    def get(self, request):
        qs = _visible(request)
        for param, field in (('control', 'control__code'), ('requirement', 'requirement_id'),
                             ('assessment', 'assessment_id'), ('task', 'task_id')):
            if request.query_params.get(param):
                qs = qs.filter(**{field: request.query_params[param]})
        return Response(EvidenceSerializer(qs[:500], many=True).data)

    @extend_schema(request={'multipart/form-data': EvidenceUploadSerializer}, responses={201: EvidenceSerializer})
    @transaction.atomic
    def post(self, request):
        s = EvidenceUploadSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = s.validated_data
        tenant_id = request.user.tenant_id
        role = getattr(request.user, 'role', '')

        task = None
        if data['task_id']:
            task = Task.objects.for_tenant(tenant_id).filter(pk=data['task_id']).first()
            if task is None:
                raise ValidationError({'task_id': ['Unknown task.']})
        if role not in UPLOADERS and not (role == EMPLOYEE and task and task.assignee_id == request.user.pk):
            raise PermissionDenied('Your role cannot upload evidence here.')

        try:
            mime = check_upload(data['file'])
        except UploadError as exc:
            raise ValidationError({exc.field: [exc.message]}) from exc

        control = requirement = assessment = answer = None
        if data['control_code']:
            control = (Control.objects.filter(code=data['control_code'], tenant__isnull=True).first()
                       or Control.objects.filter(code=data['control_code'], tenant_id=tenant_id).first())
            if control is None:
                raise ValidationError({'control_code': ['Unknown control.']})
        if data['requirement_id']:
            requirement = Requirement.objects.filter(pk=data['requirement_id'], active=True).first()
            if requirement is None:
                raise ValidationError({'requirement_id': ['Unknown requirement.']})
        if data['assessment_id']:
            assessment = Assessment.objects.for_tenant(tenant_id).filter(pk=data['assessment_id']).first()
            if assessment is None:
                raise ValidationError({'assessment_id': ['Unknown assessment.']})
        if data['question_code']:
            if assessment is None:
                raise ValidationError({'assessment_id': ['Name the assessment the answer belongs to.']})
            if assessment.status != 'in_progress':
                raise ValidationError({'assessment_id': ['This assessment is completed and can no longer change.']})
            answer = (Answer.objects.for_tenant(tenant_id).select_related('question')
                      .filter(assessment=assessment, question_id=data['question_code']).first())
            if answer is None:
                raise ValidationError({'question_code': ['Answer the question before attaching evidence.']})

        upload = data['file']
        evidence = Evidence(
            tenant_id=tenant_id, source='upload', file=upload, file_name=upload.name[:255],
            file_size=upload.size, mime_type=mime, title=data['title'] or upload.name[:255],
            control=control, requirement=requirement, assessment=assessment, task=task,
            uploaded_by_id=request.user.pk, retention_until=retention_until(request.user.tenant),
        )
        evidence.save()
        if answer is not None:
            answer.evidence.add(evidence)
            questionnaire._write_result(assessment, answer.question, answer)
        audit.record(request, 'evidence_uploaded', obj=evidence,
                     details={'hash': evidence.hash, 'size': evidence.file_size, 'mime': mime})
        return Response(EvidenceSerializer(evidence).data, status=status.HTTP_201_CREATED)


class EvidenceDetailView(APIView):
    """Read one record. Evidence is write-once: PUT, PATCH and DELETE are not allowed (405)."""

    permission_classes = [IsTenantMember]
    serializer_class = EvidenceSerializer
    http_method_names = ['get', 'options']

    def get(self, request, pk):
        return Response(EvidenceSerializer(get_object_or_404(_visible(request), pk=pk)).data)


class EvidenceDownloadLinkView(APIView):
    permission_classes = [IsTenantMember]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        evidence = get_object_or_404(_visible(request), pk=pk)
        token = signing.dumps({'e': str(evidence.pk), 'u': str(request.user.pk)}, salt=SALT)
        url = reverse('evidence-file', kwargs={'pk': evidence.pk}) + f'?token={token}'
        return Response({'url': url, 'expires_in': LINK_SECONDS})


class EvidenceFileView(APIView):
    permission_classes = [IsTenantMember]

    @extend_schema(responses={(200, 'application/octet-stream'): OpenApiTypes.BINARY})
    def get(self, request, pk):
        try:
            data = signing.loads(request.query_params.get('token', ''), salt=SALT, max_age=LINK_SECONDS)
        except signing.BadSignature as exc:
            raise NotFound('This download link has expired. Request a new one.') from exc
        if data.get('e') != str(pk) or data.get('u') != str(request.user.pk):
            raise NotFound('This download link has expired. Request a new one.')
        evidence = get_object_or_404(_visible(request), pk=pk)
        if not evidence.file:
            raise NotFound('This evidence has no file.')
        audit.record(request, 'evidence_downloaded', obj=evidence)
        return FileResponse(evidence.file.open('rb'), as_attachment=True, filename=evidence.file_name,
                            content_type=evidence.mime_type)
