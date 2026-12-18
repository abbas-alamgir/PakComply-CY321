"""Auditor grants, trust page, tenant export and deletion (BUILD_SPEC 12.2 Portal, 13.9)."""
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.core import audit, rls
from apps.core.permissions import ADMIN, DPO, AuditorReadOnly, IsTenantMember, role_required

from . import services
from .models import AuditorGrant, TenantDeletion, TrustPage
from .serializers import AuditorGrantSerializer, DeletionRequestSerializer, TrustPageSerializer

ADMIN_ONLY = [IsTenantMember, AuditorReadOnly, role_required(ADMIN, read_roles=(ADMIN, DPO))]


class AuditorGrantViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                          mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """CRUD /auditor-grants. DELETE revokes (the row is kept for the record)."""

    serializer_class = AuditorGrantSerializer
    permission_classes = ADMIN_ONLY
    pagination_class = None

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return AuditorGrant.objects.none()
        return AuditorGrant.objects.for_tenant(self.request.user.tenant_id).select_related('user', 'granted_by')

    def perform_create(self, serializer):
        grant = serializer.save(tenant=self.request.user.tenant, granted_by=self.request.user)
        audit.record(self.request, 'auditor_grant_created', obj=grant,
                     details={'auditor': grant.user.email, 'scope': grant.scope,
                              'expires_at': grant.expires_at.isoformat()})

    def perform_destroy(self, instance):
        if instance.revoked_at is None:
            instance.revoked_at = timezone.now()
            instance.save(update_fields=['revoked_at'])
            audit.record(self.request, 'auditor_grant_revoked', obj=instance)


class TrustPageView(APIView):
    """GET/PUT /trust-page: the organisation's public page settings."""

    permission_classes = ADMIN_ONLY

    def _page(self, request):
        return TrustPage.objects.for_tenant(request.user.tenant_id).first()

    @extend_schema(responses=TrustPageSerializer)
    def get(self, request):
        page = self._page(request)
        if page is None:
            return Response({'enabled': False, 'slug': '', 'headline': '', 'contact_email': '',
                             'published_controls': [], 'updated_at': None, 'public_url': ''})
        return Response(TrustPageSerializer(page, context={'request': request}).data)

    @extend_schema(request=TrustPageSerializer, responses=TrustPageSerializer)
    def put(self, request):
        page = self._page(request)
        ser = TrustPageSerializer(page, data=request.data, context={'request': request})
        ser.is_valid(raise_exception=True)
        try:
            with transaction.atomic():  # two organisations saving the same slug at once
                page = ser.save(tenant=request.user.tenant)
        except IntegrityError:
            raise ValidationError({'slug': ['This address is taken.']}) from None
        audit.record(request, 'trust_page_updated', obj=page,
                     details={'enabled': page.enabled, 'controls': len(ser.validated_data['published_controls'])})
        return Response(TrustPageSerializer(page, context={'request': request}).data)


class PublicTrustThrottle(AnonRateThrottle):
    scope = 'trust_public'


class PublicTrustView(APIView):
    """GET /public/trust/{slug}: no login. Only the published controls; never evidence."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [PublicTrustThrottle]

    @extend_schema(operation_id='public_trust_page', responses=OpenApiTypes.OBJECT)
    def get(self, request, slug):
        with rls.rls_bypass():
            page = TrustPage.all_objects.select_related('tenant').filter(slug=slug.lower(), enabled=True).first()
        if page is None:
            raise NotFound('No trust page at this address.')
        resp = Response(services.public_trust_payload(page))
        resp['Cache-Control'] = 'public, max-age=300'
        return resp


class ExportThrottle(AnonRateThrottle):
    scope = 'tenant_export'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': str(request.user.tenant_id)}


class TenantExportView(APIView):
    """GET /org/export: every tenant table as JSON and CSV in one zip (admin only)."""

    permission_classes = [IsTenantMember, role_required(ADMIN)]
    throttle_classes = [ExportThrottle]

    @extend_schema(responses={(200, 'application/zip'): OpenApiTypes.BINARY})
    def get(self, request):
        tenant = request.user.tenant
        data = services.build_export(tenant)
        audit.record(request, 'tenant_exported', object_type='tenant', object_id=str(tenant.pk),
                     details={'bytes': len(data)})
        resp = HttpResponse(data, content_type='application/zip')
        resp['Content-Disposition'] = f'attachment; filename="pakcomply-export-{timezone.now():%Y%m%d}.zip"'
        resp['Cache-Control'] = 'no-store'
        return resp


def _deletion_payload(deletion):
    if deletion is None:
        return {'scheduled': False, 'scheduled_for': None, 'requested_at': None}
    return {'scheduled': True, 'scheduled_for': deletion.scheduled_for, 'requested_at': deletion.requested_at}


class TenantDeletionView(APIView):
    """GET/POST/DELETE /org/deletion: schedule (30 days), check or cancel the organisation's deletion."""

    permission_classes = [IsTenantMember, role_required(ADMIN)]

    def _current(self, request):
        return TenantDeletion.objects.for_tenant(request.user.tenant_id).filter(purged_at__isnull=True).first()

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(_deletion_payload(self._current(request)))

    @extend_schema(request=DeletionRequestSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        ser = DeletionRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        tenant = request.user.tenant
        if ser.validated_data['confirm_name'].strip() != tenant.name:
            raise ValidationError({'confirm_name': 'Type the organisation name exactly to confirm.'})
        with transaction.atomic():
            deletion = services.schedule_deletion(tenant, request.user, request)
        return Response(_deletion_payload(deletion), status=status.HTTP_202_ACCEPTED)

    @extend_schema(responses={204: None})
    def delete(self, request):
        get_object_or_404(TenantDeletion.objects.for_tenant(request.user.tenant_id), purged_at__isnull=True)
        services.cancel_deletion(request.user.tenant, request)
        return Response(status=status.HTTP_204_NO_CONTENT)


