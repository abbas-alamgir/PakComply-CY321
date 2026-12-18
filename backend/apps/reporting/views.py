"""
Dashboard and reports API (BUILD_SPEC 10.2, 10.3, 12.2).

Admin, dpo, engineer and auditor read; admin and dpo generate reports. Employees get 403.
Reports are generated when requested (Celery is not in the project yet) and stored with
their SHA-256 hash.
"""
from __future__ import annotations

import hashlib
import logging

from django.core.files.base import ContentFile
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.compliance.models import Assessment
from apps.core import audit
from apps.core.permissions import ADMIN, AUDITOR, DPO, ENGINEER, AuditorReadOnly, IsTenantMember
from apps.portal.access import allowed_assessment_ids, scope_assessments

from . import pdf, queries
from .models import Report

logger = logging.getLogger(__name__)
LEADS = (ADMIN, DPO)
READERS = (ADMIN, DPO, ENGINEER, AUDITOR)


def _check(request, roles):
    if request.user.role not in roles:
        raise PermissionDenied('Your role does not allow this action.')


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Report
        fields = ['id', 'assessment', 'language', 'status', 'sha256', 'size_bytes', 'page_count', 'error',
                  'created_by', 'created_at']
        read_only_fields = fields


class ReportRequestSerializer(serializers.Serializer):
    language = serializers.ChoiceField(choices=Report.LANGUAGE_CHOICES, default='en')


def _reports(request):
    """Reports of the assessments the user may see (an auditor: only those the grant covers)."""
    qs = Report.objects.for_tenant(request.user.tenant_id)
    ids = allowed_assessment_ids(request.user)
    return qs if ids is None else qs.filter(assessment_id__in=ids)


class DashboardView(APIView):
    permission_classes = [IsTenantMember]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        _check(request, READERS)
        tid = request.user.tenant_id
        assessment = queries.latest_assessment(tid)
        return Response({
            **queries.summary(tid, assessment),
            'trend': queries.trend(tid),
            'integrations': queries.integrations(tid),
            'devices': queries.devices(tid),
            **queries.privacy_ops(tid),
            'disclaimer': pdf.T['en']['disclaimer'],
        })


def generate(report: Report) -> Report:
    try:
        data, pages = pdf.build(report)
    except Exception as exc:  # a broken report must not take the API down
        logger.exception('report_generation_failed')
        report.status, report.error = 'failed', type(exc).__name__
        report.save(update_fields=['status', 'error'])
        return report
    report.sha256 = hashlib.sha256(data).hexdigest()
    report.size_bytes, report.page_count, report.status = len(data), pages, 'ready'
    report.file.save(f'{report.tenant_id}/{report.pk}.pdf', ContentFile(data), save=False)
    report.save()
    return report


class ReportCreateView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(request=ReportRequestSerializer, responses={201: ReportSerializer})
    def post(self, request, pk):
        _check(request, LEADS)
        assessment = get_object_or_404(
        scope_assessments(request.user, Assessment.objects.for_tenant(request.user.tenant_id)), pk=pk)
        s = ReportRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        report = Report.objects.create(tenant_id=request.user.tenant_id, assessment=assessment,
                                       language=s.validated_data['language'], created_by=request.user)
        generate(report)
        audit.record(request, 'report_generated', obj=report, details={'status': report.status})
        return Response(ReportSerializer(report).data, status=status.HTTP_201_CREATED)


class ReportListView(APIView):
    permission_classes = [IsTenantMember]

    @extend_schema(operation_id='reports_list', responses=ReportSerializer(many=True))
    def get(self, request):
        _check(request, READERS)
        return Response(ReportSerializer(_reports(request), many=True).data)


class ReportDownloadView(APIView):
    permission_classes = [IsTenantMember]

    @extend_schema(responses={(200, 'application/pdf'): OpenApiTypes.BINARY})
    def get(self, request, pk):
        _check(request, READERS)
        report = get_object_or_404(_reports(request), pk=pk, status='ready')
        audit.record(request, 'report_downloaded', obj=report)
        return FileResponse(report.file.open('rb'), as_attachment=True, content_type='application/pdf',
                            filename=f'pakcomply-report-{report.language}-{report.created_at:%Y%m%d}.pdf')
