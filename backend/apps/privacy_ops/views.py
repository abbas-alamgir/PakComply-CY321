"""
Privacy operations API (BUILD_SPEC 11, 12.2): breaches, data subject requests, alerts.

Roles: admin, dpo, engineer and auditor read; admin and dpo write and approve the
breach notification. Employees get 403 (alerts: an empty list). Auditors never write.
Breaches and requests are registers: they are closed, never deleted (DELETE is 405).
"""
from __future__ import annotations

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import audit
from apps.core.permissions import ADMIN, AUDITOR, DPO, ENGINEER, AuditorReadOnly, IsTenantMember

from . import clocks
from .alerts import ALL_TYPES
from .models import Alert, AlertPreference, Breach, DataSubjectRequest
from .serializers import AlertSerializer, BreachSerializer, ExtendSerializer, PreferenceSerializer, RequestSerializer

LEADS = (ADMIN, DPO)
READERS = (ADMIN, DPO, ENGINEER, AUDITOR)


def _check(request, write=None):
    write = request.method not in ('GET', 'HEAD', 'OPTIONS') if write is None else write
    if request.user.role not in (LEADS if write else READERS):
        raise PermissionDenied('Your role does not allow this action.')


def _next_reference(model, tenant_id, prefix):
    year = timezone.now().year
    count = model.objects.for_tenant(tenant_id).filter(reference__startswith=f'{prefix}-{year}-').count()
    return f'{prefix}-{year}-{count + 1:04d}'


class _Base:
    permission_classes = [IsTenantMember, AuditorReadOnly]
    pagination_class = None
    model = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        _check(request)

    def get_queryset(self):
        return self.model.objects.for_tenant(self.request.user.tenant_id)

    def after_write(self):
        clocks.check_clocks(self.request.user.tenant_id)


class BreachList(_Base, generics.ListCreateAPIView):
    model = Breach
    serializer_class = BreachSerializer

    def perform_create(self, serializer):
        tid = self.request.user.tenant_id
        with transaction.atomic():
            breach = serializer.save(tenant_id=tid, owner=self.request.user,
                                     reference=_next_reference(Breach, tid, 'BR'))
        audit.record(self.request, 'breach_recorded', obj=breach)
        self.after_write()


class BreachDetail(_Base, generics.RetrieveUpdateAPIView):
    model = Breach
    serializer_class = BreachSerializer

    def perform_update(self, serializer):
        breach = serializer.instance
        data = serializer.validated_data
        new_status = data.get('status', breach.status)
        notified_at = data.get('commission_notified_at', breach.commission_notified_at)
        extra = {}
        if notified_at and new_status == 'open':
            extra['status'] = new_status = 'notified'
        if new_status == 'notified' and not notified_at:
            raise ValidationError({'commission_notified_at': ['Record when the Commission was notified.']})
        if new_status == 'closed':
            deadline = breach.aware_at + clocks.duration('breach')
            late = notified_at is None or notified_at > deadline
            if late and timezone.now() > deadline and not data.get('delay_reason', breach.delay_reason).strip():
                raise ValidationError({'delay_reason': [
                    'The 72-hour deadline has passed without a timely notice. Record the reason for the delay.']})
            extra['closed_at'] = timezone.now()
        obj = serializer.save(**extra)
        audit.record(self.request, 'breach_closed' if new_status == 'closed' else 'breach_updated', obj=obj)
        self.after_write()


def notification_draft(breach) -> dict:
    """The 4 items s.13(3) requires in the notice to the Commission."""
    from apps.tenancy.models import User
    dpo = User.objects.filter(tenant_id=breach.tenant_id, role='dpo', status='active').order_by('date_joined').first()
    contact = (breach.tenant.settings_json or {}).get('dpo_contact') or (
        f'{dpo.name or dpo.email} <{dpo.email}>' if dpo else '')
    cats = ', '.join(c.name for c in breach.data_categories.all()) or 'not yet known'
    items = {
        'nature': (f'{breach.description}\nData categories: {cats}. Approximate number of people affected: '
                   f'{breach.approx_subjects if breach.approx_subjects is not None else "not yet known"}. '
                   f'Approximate number of records: '
                   f'{breach.approx_records if breach.approx_records is not None else "not yet known"}.'),
        'dpo_contact': contact or 'No data protection officer recorded. Add one before sending.',
        'consequences': breach.consequences or 'To be assessed.',
        'measures': breach.measures or 'To be decided.',
    }
    text = (f'Personal data breach notification to the National Commission for Personal Data Protection\n'
            f'Organisation: {breach.tenant.name}\nReference: {breach.reference}\n'
            f'Became aware: {breach.aware_at:%Y-%m-%d %H:%M %Z}\n\n'
            f'1. Nature of the breach (s.13(3)(a))\n{items["nature"]}\n\n'
            f'2. Data protection officer contact (s.13(3)(b))\n{items["dpo_contact"]}\n\n'
            f'3. Likely consequences (s.13(3)(c))\n{items["consequences"]}\n\n'
            f'4. Measures taken or proposed (s.13(3)(d))\n{items["measures"]}\n')
    if clocks.breach_notified_late(breach) and timezone.now() > breach.aware_at + clocks.duration('breach'):
        text += f'\nReason for the delay\n{breach.delay_reason or "To be recorded."}\n'
    return {'items': items, 'text': text, 'approved_at': breach.notification_approved_at,
            'approved_by': str(breach.notification_approved_by_id or '') or None}


class NotificationDraftView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        _check(request)
        breach = get_object_or_404(Breach.objects.for_tenant(request.user.tenant_id), pk=pk)
        return Response(notification_draft(breach))


class NotificationApproveView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        _check(request)
        breach = get_object_or_404(Breach.objects.for_tenant(request.user.tenant_id), pk=pk)
        breach.notification_approved_at = timezone.now()
        breach.notification_approved_by = request.user
        breach.save(update_fields=['notification_approved_at', 'notification_approved_by', 'updated_at'])
        audit.record(request, 'breach_notification_approved', obj=breach)
        return Response(notification_draft(breach))


class RequestList(_Base, generics.ListCreateAPIView):
    model = DataSubjectRequest
    serializer_class = RequestSerializer

    def perform_create(self, serializer):
        tid = self.request.user.tenant_id
        received = serializer.validated_data.get('received_at') or timezone.now()
        due = received + clocks.duration(clocks.request_kind(serializer.validated_data['type']))
        with transaction.atomic():
            obj = serializer.save(tenant_id=tid, owner=self.request.user, received_at=received, due_at=due,
                                  status='open', reference=_next_reference(DataSubjectRequest, tid, 'DSR'))
        audit.record(self.request, 'request_recorded', obj=obj)
        self.after_write()


class RequestDetail(_Base, generics.RetrieveUpdateAPIView):
    model = DataSubjectRequest
    serializer_class = RequestSerializer

    def perform_update(self, serializer):
        new_status = serializer.validated_data.get('status')
        extra = {'closed_at': timezone.now()} if new_status in ('completed', 'refused') else {}
        obj = serializer.save(**extra)
        audit.record(self.request, f'request_{new_status or "updated"}', obj=obj)
        self.after_write()


class RequestExtendView(APIView):
    """Access and correction requests may be extended once by 14 days, with notice (R-17.2)."""
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(request=ExtendSerializer, responses=RequestSerializer)
    def post(self, request, pk):
        _check(request)
        dsr = get_object_or_404(DataSubjectRequest.objects.for_tenant(request.user.tenant_id), pk=pk)
        days = clocks.config(clocks.request_kind(dsr.type)).get('extension_days')
        if not days:
            raise ValidationError({'type': ['Only access and correction requests can be extended.']})
        if dsr.status != 'open':
            raise ValidationError({'status': ['Only an open request that has not been extended can be extended.']})
        s = ExtendSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if timezone.now() > dsr.due_at:
            raise ValidationError({'status': ['The deadline has passed; it can no longer be extended.']})
        dsr.extension_reason = s.validated_data['extension_reason']
        dsr.commission_notified_at = s.validated_data['commission_notified_at']
        dsr.extended_due_at = dsr.due_at + timezone.timedelta(days=days)
        dsr.status = 'extended'
        dsr.save()
        audit.record(request, 'request_extended', obj=dsr)
        clocks.check_clocks(request.user.tenant_id)
        return Response(RequestSerializer(dsr).data)


class AlertListView(APIView):
    permission_classes = [IsTenantMember]

    @extend_schema(operation_id='alerts_list', responses=AlertSerializer(many=True))
    def get(self, request):
        if request.user.role not in READERS:
            return Response([])
        alerts = Alert.objects.for_tenant(request.user.tenant_id)[:200]
        read_ids = set(request.user.read_alerts.values_list('pk', flat=True))
        return Response(AlertSerializer(alerts, many=True, context={'read_ids': read_ids}).data)


class AlertReadView(APIView):
    """Auditors never write (AGENTS.md rule 3), so they cannot mark alerts read either."""
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(request=None, responses={204: None})
    def post(self, request, pk):
        if request.user.role not in READERS:
            raise PermissionDenied('Your role does not allow this action.')
        alert = get_object_or_404(Alert.objects.for_tenant(request.user.tenant_id), pk=pk)
        alert.read_by.add(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AlertPreferenceView(APIView):
    permission_classes = [IsTenantMember, AuditorReadOnly]

    @extend_schema(responses=PreferenceSerializer)
    def get(self, request):
        pref = AlertPreference.objects.filter(user=request.user).first()
        return Response({'email_types': pref.email_types if pref else ALL_TYPES})

    @extend_schema(request=PreferenceSerializer, responses=PreferenceSerializer)
    def put(self, request):
        s = PreferenceSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        AlertPreference.objects.update_or_create(
            user=request.user, defaults={'tenant_id': request.user.tenant_id,
                                         'email_types': sorted(set(s.validated_data['email_types']))})
        return Response({'email_types': sorted(set(s.validated_data['email_types']))})
