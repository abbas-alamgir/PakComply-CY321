"""
Agent API (BUILD_SPEC 8.9, 12.2, 12.3).

* POST /agent/enroll-code      admin or engineer: a code valid 24 hours, limited uses
* POST /agent/enroll           anonymous: exchanges a code for a per-device token
* POST /agent/report           device token (Bearer): stores the report, runs the device tests
* GET  /devices                admin, dpo, engineer, auditor
* POST /devices/{id}/retire    admin or engineer: revokes the token

Only hashes of codes and tokens are stored. A retired device's token is rejected.
"""
from __future__ import annotations

import secrets
from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, Throttled, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.compliance.engine import ingest
from apps.compliance.models import TestResult
from apps.core import audit, rls
from apps.core.permissions import ADMIN, AUDITOR, DPO, ENGINEER, AuditorReadOnly, IsTenantMember
from apps.inventory.models import Device
from apps.tenancy.models import hash_token

from .models import AgentEnrollCode

MANAGERS = (ADMIN, ENGINEER)
READERS = (ADMIN, DPO, ENGINEER, AUDITOR)
CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # no 0/O or 1/I
CODE_TTL_HOURS = 24
REPORT_INTERVAL_HOURS = 6
MAX_REPORT_BYTES = 64 * 1024
CHECK_KEYS = ('disk_encryption', 'os', 'last_patch_date', 'firewall', 'antivirus', 'screen_lock', 'local_admins')


def new_code() -> str:
    raw = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(12))
    return f'{raw[:4]}-{raw[4:8]}-{raw[8:]}'


def normalise_code(code: str) -> str:
    return code.strip().upper().replace(' ', '')


def _require(request, roles):
    if request.user.role not in roles:
        raise PermissionDenied('Your role does not allow this action.')


class CodeSerializer(serializers.Serializer):
    max_uses = serializers.IntegerField(min_value=1, max_value=500, default=10)


class EnrollSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=40)
    hostname = serializers.CharField(max_length=255)
    os = serializers.ChoiceField(choices=['Windows', 'macOS', 'Linux'])
    os_version = serializers.CharField(max_length=50, allow_blank=True, default='')
    agent_version = serializers.CharField(max_length=30, allow_blank=True, default='')
    owner_email = serializers.EmailField(required=False, allow_null=True)


class AgentReportSerializer(serializers.Serializer):
    hostname = serializers.CharField(max_length=255)
    os_version = serializers.CharField(max_length=50, allow_blank=True, default='')
    agent_version = serializers.CharField(max_length=30, allow_blank=True, default='')
    checks = serializers.DictField(child=serializers.DictField())

    def validate_checks(self, value):
        unknown = set(value) - set(CHECK_KEYS)
        if unknown:
            raise ValidationError(f'Unknown checks: {", ".join(sorted(unknown))}.')
        return value


class DeviceSerializer(serializers.ModelSerializer):
    last_seen = serializers.DateTimeField(source='agent_last_check', read_only=True)
    results = serializers.SerializerMethodField()

    class Meta:
        model = Device
        fields = ['id', 'hostname', 'os', 'os_version', 'agent_version', 'owner_email', 'enrolled_at',
                  'last_seen', 'retired_at', 'disk_encrypted', 'results']

    def get_results(self, obj) -> dict[str, str]:
        return self.context.get('results', {}).get(obj.resource_id, {})


class EnrollCodeView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(operation_id='agent_enroll_code_create', request=CodeSerializer, responses={201: inline_serializer(
        'EnrollCode', {'id': serializers.UUIDField(), 'code': serializers.CharField(),
                       'expires_at': serializers.DateTimeField(), 'max_uses': serializers.IntegerField()})})
    def post(self, request):
        _require(request, MANAGERS)
        data = CodeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        code = new_code()
        obj = AgentEnrollCode.objects.create(
            tenant_id=request.user.tenant_id, code_hash=hash_token(normalise_code(code)),
            expires_at=timezone.now() + timedelta(hours=CODE_TTL_HOURS),
            max_uses=data.validated_data['max_uses'], created_by=request.user,
        )
        audit.record(request, 'agent_code_created', obj=obj, details={'max_uses': obj.max_uses})
        return Response({'id': obj.pk, 'code': code, 'expires_at': obj.expires_at, 'max_uses': obj.max_uses},
                        status=status.HTTP_201_CREATED)


class EnrollView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = 'auth'
    INVALID = 'This enrolment code is invalid, has expired or has been used up. Ask your IT admin for a new one.'

    @extend_schema(operation_id='agent_enroll', request=EnrollSerializer, responses={201: inline_serializer(
        'AgentToken', {'device_id': serializers.UUIDField(), 'token': serializers.CharField(),
                       'report_interval_hours': serializers.IntegerField()})})
    def post(self, request):
        data = EnrollSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        with rls.rls_bypass():
            code = (AgentEnrollCode.all_objects.select_related('tenant')
                    .filter(code_hash=hash_token(normalise_code(v['code']))).first())
        if code is None or not code.is_usable:
            raise ValidationError({'code': self.INVALID})
        token = secrets.token_urlsafe(32)
        with rls.tenant_scope(code.tenant), transaction.atomic():
            locked = AgentEnrollCode.objects.select_for_update().get(pk=code.pk)
            if not locked.is_usable:
                raise ValidationError({'code': self.INVALID})
            locked.uses += 1
            locked.save(update_fields=['uses'])
            device = Device.objects.create(
                tenant=code.tenant, hostname=v['hostname'], os=v['os'], os_version=v['os_version'],
                agent_version=v['agent_version'], owner_email=v.get('owner_email'),
                agent_token_hash=hash_token(token), enrolled_at=timezone.now(),
            )
        audit.record(request, 'device_enrolled', obj=device, tenant=code.tenant, details={'hostname': device.hostname})
        return Response({'device_id': device.pk, 'token': token, 'report_interval_hours': REPORT_INTERVAL_HOURS},
                        status=status.HTTP_201_CREATED)


class DeviceReportThrottle(SimpleRateThrottle):
    """12 reports per hour per device (BUILD_SPEC 13.5)."""

    scope = 'agent_report'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': str(view.device.pk)}


def device_from_token(request) -> Device:
    header = request.headers.get('Authorization', '')
    scheme, _, token = header.partition(' ')
    if scheme.lower() != 'bearer' or not token.strip():
        raise AuthenticationFailed('A device token is required.')
    with rls.rls_bypass():
        device = (Device.all_objects.select_related('tenant')
                  .filter(agent_token_hash=hash_token(token.strip())).exclude(agent_token_hash='').first())  # nosec B106
    if device is None or device.retired_at is not None:
        raise AuthenticationFailed('This device token is invalid or the device was retired.')
    return device


def state_from_report(device: Device, data: dict) -> dict:
    checks = data['checks']
    os_info = checks.get('os') or {}
    return {'os': device.os, 'os_version': data['os_version'] or os_info.get('version', ''),
            'hostname': data['hostname'], 'agent_version': data['agent_version'], 'checks': checks}


class ReportView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []  # throttled per device, after the token is checked
    device = None

    def get_authenticate_header(self, request):
        return 'Bearer realm="pakcomply-agent"'  # makes a bad token a 401, not a 403

    @extend_schema(operation_id='agent_report', request=AgentReportSerializer, responses={200: inline_serializer(
        'AgentReportResult', {'results': serializers.DictField(child=serializers.CharField())})})
    def post(self, request):
        if int(request.headers.get('Content-Length') or 0) > MAX_REPORT_BYTES:
            raise ValidationError('The report is too large.')
        self.device = device_from_token(request)
        throttle = DeviceReportThrottle()
        if not throttle.allow_request(request, self):
            raise Throttled(throttle.wait())
        data = AgentReportSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        device = self.device
        with rls.tenant_scope(device.tenant), transaction.atomic():
            state = state_from_report(device, v)
            enc = (v['checks'].get('disk_encryption') or {}).get('status')
            lock = v['checks'].get('screen_lock') or {}
            device.hostname = v['hostname']
            device.os_version = state['os_version'][:50]
            device.agent_version = v['agent_version']
            device.state_json = state
            device.disk_encrypted = enc == 'on'
            device.screen_lock = bool(lock.get('timeout_seconds')) and int(lock['timeout_seconds']) <= 900
            device.agent_last_check = timezone.now()
            device.save()
            results = ingest.observe(device.tenant, type_='device', external_id=device.resource_id,
                                     name=device.hostname, state=state, prefix='T-DEV-')
            ingest.reevaluate_current(device.tenant)
        return Response({'results': {r.test.code: r.status for r in results}})


class DeviceListView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(operation_id='devices_list', responses=DeviceSerializer(many=True))
    def get(self, request):
        _require(request, READERS)
        tid = request.user.tenant_id
        devices = list(Device.objects.for_tenant(tid).order_by('retired_at', 'hostname'))
        latest: dict[str, dict[str, str]] = {}
        rows = (TestResult.objects.for_tenant(tid)
                .filter(resource_id__in=[d.resource_id for d in devices], test__code__startswith='T-DEV-')
                .order_by('-evaluated_at').values_list('resource_id', 'test__code', 'status'))
        for resource_id, code, st in rows:
            latest.setdefault(resource_id, {}).setdefault(code, st)
        return Response(DeviceSerializer(devices, many=True, context={'results': latest}).data)


class DeviceRetireView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(operation_id='device_retire', request=None, responses=DeviceSerializer)
    def post(self, request, pk):
        _require(request, MANAGERS)
        device = get_object_or_404(Device.objects.for_tenant(request.user.tenant_id), pk=pk)
        if device.retired_at is not None:
            raise ValidationError('This device is already retired.')
        with transaction.atomic():
            device.retired_at = timezone.now()
            device.agent_token_hash = ''  # nosec B105 - revokes the token; not a password
            device.save(update_fields=['retired_at', 'agent_token_hash'])
            ingest.withdraw(device.tenant, external_id=device.resource_id, prefix='T-DEV-', reason='Device retired')
        audit.record(request, 'device_retired', obj=device)
        return Response(DeviceSerializer(device).data)
