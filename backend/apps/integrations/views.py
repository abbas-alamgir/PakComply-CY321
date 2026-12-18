"""
Integrations API (BUILD_SPEC 12.2, 12.3).

* GET    /integrations             admin, dpo, engineer, auditor
* POST   /integrations             admin, engineer
* PATCH  /integrations/{id}        admin, engineer (schedule, options, new credential, enabled)
* DELETE /integrations/{id}        admin, engineer: disables it and wipes its credential
* POST   /integrations/{id}/run    admin, engineer: "Run now"
* GET    /integrations/{id}/runs   readers: the last 20 runs (no raw data)
"""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from apps.core import audit
from apps.core.permissions import ADMIN, AUDITOR, DPO, ENGINEER, AuditorReadOnly, IsTenantMember, role_required

from .connectors import TransientConnectorError
from .models import Integration
from .serializers import ConnectorRunSerializer, IntegrationSerializer

CanManage = role_required(ADMIN, ENGINEER, read_roles=(ADMIN, DPO, ENGINEER, AUDITOR))


class RunNowThrottle(SimpleRateThrottle):
    scope = 'connector_run'

    def get_cache_key(self, request, view):  # per organisation, not per user
        return self.cache_format % {'scope': self.scope, 'ident': request.user.tenant_id}


class IntegrationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                         mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = IntegrationSerializer
    permission_classes = [IsTenantMember, AuditorReadOnly, CanManage]
    http_method_names = ['get', 'post', 'patch', 'delete']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):  # schema generation
            return Integration.objects.none()
        return Integration.objects.for_tenant(self.request.user.tenant_id).order_by('type', 'created_at')

    def perform_create(self, serializer):
        obj = serializer.save()
        audit.record(self.request, 'integration_created', obj=obj, details={'type': obj.type})

    def perform_update(self, serializer):
        changed = sorted(k for k in serializer.validated_data if k != 'credential')
        rotated = 'credential' in serializer.validated_data
        obj = serializer.save()
        audit.record(self.request, 'integration_updated', obj=obj,
                     details={'fields': changed, 'credential_replaced': rotated})

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        obj.status, obj.credential_enc = 'disabled', ''
        obj.save(update_fields=['status', 'credential_enc', 'updated_at'])
        audit.record(request, 'integration_disabled', obj=obj, details={'credential_wiped': True})
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=None, responses={202: IntegrationSerializer})
    @action(detail=True, methods=['post'], throttle_classes=[RunNowThrottle])
    def run(self, request, pk=None):
        from .tasks import run_integration

        obj = self.get_object()
        if obj.type not in Integration.LIVE_TYPES:
            raise ValidationError({'detail': 'This connector type has no live connector.'})
        if obj.status == 'disabled' or not obj.has_credential:
            raise ValidationError({'detail': 'Enable the integration and add a credential first.'})
        try:
            run_integration.delay(str(obj.pk), trigger='manual')
        except TransientConnectorError:
            pass  # tasks ran inline (no broker) and the retries are used up: the run row records the error
        audit.record(request, 'integration_run_requested', obj=obj)
        obj.refresh_from_db()
        return Response(self.get_serializer(obj).data, status=status.HTTP_202_ACCEPTED)


    @extend_schema(responses={200: ConnectorRunSerializer(many=True)})
    @action(detail=True, methods=['get'])
    def runs(self, request, pk=None):
        obj = self.get_object()
        return Response(ConnectorRunSerializer(obj.runs.all()[:20], many=True).data)
