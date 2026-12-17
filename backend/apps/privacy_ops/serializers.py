import re

from django.db.models import Q
from rest_framework import serializers

from apps.inventory.models import DataCategory

from . import clocks
from .models import Alert, Breach, DataSubjectRequest

# Obvious personal data values: CNIC, email address, Pakistani mobile number, card-like digit runs.
PERSONAL_DATA = re.compile(
    r'\b\d{5}-?\d{7}-?\d\b|[\w.+-]+@[\w-]+\.[\w.]+|(\+92|0)3\d{2}[- ]?\d{7}\b|\b(?:\d[ -]?){13,19}\b')



class BreachSerializer(serializers.ModelSerializer):
    clock = serializers.SerializerMethodField()
    data_categories = serializers.PrimaryKeyRelatedField(
        many=True, required=False, queryset=DataCategory.objects.none())

    class Meta:
        model = Breach
        fields = ['id', 'reference', 'detected_at', 'aware_at', 'description', 'data_categories', 'approx_subjects',
                  'approx_records', 'consequences', 'measures', 'commission_notified_at', 'subjects_notified_at',
                  'delay_reason', 'status', 'owner', 'notification_approved_at', 'notification_approved_by',
                  'closed_at', 'clock', 'created_at', 'updated_at']
        read_only_fields = ['id', 'reference', 'owner', 'notification_approved_at', 'notification_approved_by',
                            'closed_at', 'clock', 'created_at', 'updated_at']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        tid = getattr(getattr(request, 'user', None), 'tenant_id', None)
        self.fields['data_categories'].child_relation.queryset = DataCategory.objects.filter(
            Q(tenant_id=tid) | Q(tenant__isnull=True))

    def get_clock(self, obj) -> dict:
        return clocks.breach_state(obj).as_dict()

    def validate_description(self, value):
        if PERSONAL_DATA.search(value):
            raise serializers.ValidationError(
                'Describe the breach without personal data values such as CNIC numbers, emails or phone numbers.')
        return value

    def validate(self, attrs):
        inst = self.instance
        detected = attrs.get('detected_at', getattr(inst, 'detected_at', None))
        aware = attrs.get('aware_at', getattr(inst, 'aware_at', None))
        if detected and aware and aware < detected:
            raise serializers.ValidationError({'aware_at': ['Cannot be before the breach was detected.']})
        if inst is not None and inst.status == 'closed':
            raise serializers.ValidationError({'status': ['A closed breach cannot be changed.']})
        return attrs


class RequestSerializer(serializers.ModelSerializer):
    clock = serializers.SerializerMethodField()
    effective_due_at = serializers.DateTimeField(read_only=True)

    class Meta:
        model = DataSubjectRequest
        fields = ['id', 'reference', 'type', 'received_at', 'due_at', 'extended_due_at', 'effective_due_at',
                  'extension_reason', 'commission_notified_at', 'status', 'outcome', 'refusal_reason', 'closed_at',
                  'owner', 'clock', 'created_at', 'updated_at']
        read_only_fields = ['id', 'reference', 'due_at', 'extended_due_at', 'extension_reason',
                            'commission_notified_at', 'closed_at', 'owner', 'clock', 'created_at', 'updated_at']

    def get_clock(self, obj) -> dict:
        return clocks.request_state(obj).as_dict()

    def validate(self, attrs):
        inst = self.instance
        if inst is not None:
            if inst.status in ('completed', 'refused'):
                raise serializers.ValidationError({'status': ['A closed request cannot be changed.']})
            if 'type' in attrs and attrs['type'] != inst.type:
                raise serializers.ValidationError({'type': ['The type cannot change once the clock has started.']})
            if 'received_at' in attrs and attrs['received_at'] != inst.received_at:
                raise serializers.ValidationError({'received_at': ['The received time cannot change.']})
        status = attrs.get('status')
        if status == 'extended':
            raise serializers.ValidationError({'status': ['Use the extend action, which records the notice.']})
        if status == 'refused' and not attrs.get('refusal_reason'):
            raise serializers.ValidationError({'refusal_reason': ['Choose one of the grounds the Bill allows.']})
        if status == 'completed' and not (attrs.get('outcome') or getattr(inst, 'outcome', '')).strip():
            raise serializers.ValidationError({'outcome': ['Record what was done.']})
        return attrs


class ExtendSerializer(serializers.Serializer):
    extension_reason = serializers.CharField()
    commission_notified_at = serializers.DateTimeField()


class AlertSerializer(serializers.ModelSerializer):
    read = serializers.SerializerMethodField()

    class Meta:
        model = Alert
        fields = ['id', 'type', 'severity', 'title', 'message', 'object_type', 'object_id', 'created_at', 'read']
        read_only_fields = fields

    def get_read(self, obj) -> bool:
        return obj.pk in self.context.get('read_ids', set())


class PreferenceSerializer(serializers.Serializer):
    email_types = serializers.ListField(child=serializers.ChoiceField(choices=[t for t, _ in
                                                                               Alert._meta.get_field('type').choices]))


