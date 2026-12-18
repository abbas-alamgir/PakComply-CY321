"""
Website scanner API (BUILD_SPEC 8.6, 12.2).

* POST /website/scan          admin, dpo, engineer: scans 1-5 pages now (20 per hour per tenant)
* GET  /website/scans         admin, dpo, engineer, auditor
* GET  /website/scans/{id}    the same readers; another tenant's scan is 404

Each page becomes a ``website`` Resource whose T-WEB-* tests are written as
TestResults; a found privacy policy is sent to the policy analyzer; the current
assessment is then re-evaluated, which also creates mismatches.
"""
from __future__ import annotations

import hashlib
import logging
from urllib.parse import urlparse

from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.compliance.engine import ingest
from apps.core import audit
from apps.core.permissions import ADMIN, AUDITOR, DPO, ENGINEER, AuditorReadOnly, IsTenantMember

from . import scanner
from .models import WebsiteScan

logger = logging.getLogger(__name__)
SCANNERS = (ADMIN, DPO, ENGINEER)
READERS = (ADMIN, DPO, ENGINEER, AUDITOR)
MAX_URLS = 5


def _require(request, roles):
    if request.user.role not in roles:
        raise PermissionDenied('Your role does not allow this action.')


class TenantScanThrottle(SimpleRateThrottle):
    """20 scans per hour per tenant (BUILD_SPEC 13.5)."""

    scope = 'scan'

    def get_cache_key(self, request, view):
        if request.method != 'POST' or not request.user.is_authenticated:
            return None
        return self.cache_format % {'scope': self.scope, 'ident': str(request.user.tenant_id)}


class ScanRequestSerializer(serializers.Serializer):
    urls = serializers.ListField(child=serializers.CharField(max_length=500), min_length=1, max_length=MAX_URLS)
    child_directed = serializers.BooleanField(default=False)


class WebsiteScanSerializer(serializers.ModelSerializer):
    class Meta:
        model = WebsiteScan
        fields = ['id', 'urls', 'status', 'started_at', 'finished_at', 'result_json', 'child_directed']


def resource_id(url: str) -> str:
    parsed = urlparse(url)
    key = f'web:{parsed.hostname}{parsed.path.rstrip("/")}'
    return key if len(key) <= 100 else 'web:' + hashlib.sha256(key.encode()).hexdigest()[:64]


def send_policy_to_analyzer(tenant_id, user, policy_url: str) -> str:
    """Fetch the policy page and analyse it, unless the newest stored notice has the same text."""
    from apps.inventory import policy_analyzer
    from apps.inventory.models import PolicyDocument

    try:
        text = policy_analyzer.text_from_url(policy_url).strip()[: policy_analyzer.MAX_TEXT]
    except Exception as exc:  # a policy fetch problem must not fail the scan
        return f'The policy page could not be read ({type(exc).__name__}).'
    if not text:
        return 'The policy page has no text.'
    docs = PolicyDocument.objects.for_tenant(tenant_id)
    latest = docs.order_by('-version').first()
    if latest and latest.text == text:
        return 'The policy page is unchanged since the last analysis.'
    with transaction.atomic():
        last = docs.select_for_update().aggregate(v=Max('version'))['v']
        doc = PolicyDocument.objects.create(
            tenant_id=tenant_id, source='url', url=policy_url[:500], text=text,
            language=policy_analyzer.detect_languages(text)['primary'], version=(last or 0) + 1, uploaded_by=user,
        )
    policy_analyzer.analyse(doc)
    return f'The policy page was analysed (version {doc.version}).'


class ScanView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]
    throttle_classes = [TenantScanThrottle]

    @extend_schema(operation_id='website_scan', request=ScanRequestSerializer, responses={201: WebsiteScanSerializer})
    def post(self, request):
        _require(request, SCANNERS)
        body = ScanRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        v = body.validated_data
        tenant = request.user.tenant
        run = WebsiteScan.objects.create(tenant=tenant, urls=v['urls'], child_directed=v['child_directed'],
                                         created_by=request.user)
        pages, failed = [], 0
        for url in v['urls']:
            try:
                page = scanner.scan(url, child_directed=v['child_directed'])
            except scanner.ScanError as exc:
                failed += 1
                pages.append({'url': url, 'error': str(exc)})
                continue
            if page['policy_url']:
                page['policy_analysis'] = send_policy_to_analyzer(tenant.pk, request.user, page['policy_url'])
            ingest.observe(tenant, type_='website', external_id=resource_id(page['url']), name=page['url'],
                           state={'url': page['url'], 'child_directed': v['child_directed'], 'checks': page['checks']},
                           prefix='T-WEB-')
            pages.append(page)
        if failed < len(v['urls']):
            ingest.reevaluate_current(tenant)
        run.result_json = {'pages': pages}
        run.status = 'failed' if failed == len(v['urls']) else 'done'
        run.finished_at = timezone.now()
        run.save(update_fields=['result_json', 'status', 'finished_at'])
        audit.record(request, 'website_scanned', obj=run, details={'urls': v['urls'], 'status': run.status})
        return Response(WebsiteScanSerializer(run).data, status=status.HTTP_201_CREATED)


class ScanListView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(operation_id='website_scans_list', responses=WebsiteScanSerializer(many=True))
    def get(self, request):
        _require(request, READERS)
        scans = WebsiteScan.objects.for_tenant(request.user.tenant_id)[:50]
        return Response(WebsiteScanSerializer(scans, many=True).data)


class ScanDetailView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(operation_id='website_scan_retrieve', responses=WebsiteScanSerializer)
    def get(self, request, pk):
        _require(request, READERS)
        scan = get_object_or_404(WebsiteScan.objects.for_tenant(request.user.tenant_id), pk=pk)
        return Response(WebsiteScanSerializer(scan).data)
