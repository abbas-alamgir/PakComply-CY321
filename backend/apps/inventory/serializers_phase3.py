"""Phase 3 serializers: ROPA, vendors, transfers and the notice register."""
from rest_framework import serializers

from apps.evidence.models import Evidence

from .models import (
    CrossBorderTransfer,
    DataCategory,
    DataStore,
    PolicyAnalysis,
    PolicyDocument,
    ProcessingActivity,
    Vendor,
)


class TenantScopedMixin:
    """Limit every related-object field to the caller's organisation."""

    tenant_fields: dict = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        tenant_id = getattr(getattr(request, 'user', None), 'tenant_id', None)
        for name, qs_fn in self.tenant_fields.items():
            field = self.fields.get(name)
            if field is None:
                continue
            target = getattr(field, 'child_relation', field)
            target.queryset = qs_fn(tenant_id)


def _evidence(tid):
    return Evidence.objects.filter(tenant_id=tid)


class DataStoreWriteSerializer(TenantScopedMixin, serializers.ModelSerializer):
    class Meta:
        model = DataStore
        fields = ['id', 'name', 'kind', 'provider', 'region', 'country', 'in_pakistan', 'encrypted_at_rest',
                  'classification_status', 'resource', 'location_attested_by', 'location_attested_at']
        read_only_fields = ['id', 'resource', 'location_attested_by', 'location_attested_at']

    def validate_country(self, value):
        return value.upper()


class DataCategorySerializer(serializers.ModelSerializer):
    is_global = serializers.SerializerMethodField()

    class Meta:
        model = DataCategory
        fields = ['id', 'code', 'name', 'name_ur', 'data_class', 'sensitive_type', 'concerns_children', 'active',
                  'is_global']
        read_only_fields = ['id', 'is_global']

    def get_is_global(self, obj) -> bool:
        return obj.tenant_id is None


class VendorSerializer(TenantScopedMixin, serializers.ModelSerializer):
    tenant_fields = {'contract_evidence': _evidence, 'security_review_evidence': _evidence}

    class Meta:
        model = Vendor
        fields = ['id', 'name', 'role', 'country', 'handles_personal_data', 'contract_evidence',
                  'security_review_evidence', 'last_review_at', 'listed_in_notice', 'listed_in_notice_source',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'listed_in_notice_source', 'created_at', 'updated_at']

    def validate_country(self, value):
        return value.upper()

    def validate(self, attrs):
        # A person setting listed_in_notice overrides the analyzer; record that (BUILD_SPEC 8.4).
        if 'listed_in_notice' in attrs:
            attrs['listed_in_notice_source'] = 'manual'
        return attrs


class ProcessingActivitySerializer(TenantScopedMixin, serializers.ModelSerializer):
    tenant_fields = {
        'categories': lambda tid: DataCategory.objects.filter(models_q_global_or_tenant(tid)),
        'data_stores': lambda tid: DataStore.objects.filter(tenant_id=tid),
        'vendors': lambda tid: Vendor.objects.filter(tenant_id=tid),
    }
    highest_data_class = serializers.ReadOnlyField()

    class Meta:
        model = ProcessingActivity
        fields = ['id', 'name', 'purpose', 'legal_basis', 'legal_basis_note', 'categories', 'data_stores',
                  'vendors', 'subject_types', 'retention_period_days', 'retention_mechanism', 'cross_border',
                  'destination_countries', 'children_data', 'age_verification', 'parental_consent',
                  'automated_decisions', 'explicit_consent_obtained', 'sensitive_condition', 'owner',
                  'highest_data_class', 'created_at', 'updated_at']
        read_only_fields = ['id', 'owner', 'highest_data_class', 'created_at', 'updated_at']

    def validate_subject_types(self, value):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise serializers.ValidationError('Give a list of text values.')
        return value

    def validate_destination_countries(self, value):
        if not isinstance(value, list) or not all(isinstance(v, str) and len(v) == 2 for v in value):
            raise serializers.ValidationError('Give a list of 2-letter country codes.')
        return [v.upper() for v in value]


def models_q_global_or_tenant(tid):
    from django.db.models import Q
    return Q(tenant_id=tid) | Q(tenant__isnull=True)


class TransferSerializer(TenantScopedMixin, serializers.ModelSerializer):
    tenant_fields = {
        'activity': lambda tid: ProcessingActivity.objects.filter(tenant_id=tid),
        'vendor': lambda tid: Vendor.objects.filter(tenant_id=tid),
        'evidence': _evidence,
    }

    class Meta:
        model = CrossBorderTransfer
        fields = ['id', 'activity', 'vendor', 'destination_country', 'data_class', 'basis', 'evidence', 'created_at']
        read_only_fields = ['id', 'created_at']

    def validate_destination_country(self, value):
        if len(value) != 2:
            raise serializers.ValidationError('Use a 2-letter country code.')
        return value.upper()


class PolicyDocumentSerializer(serializers.ModelSerializer):
    latest_score = serializers.SerializerMethodField()

    class Meta:
        model = PolicyDocument
        fields = ['id', 'source', 'url', 'file_ref', 'text', 'text_hash', 'language', 'version', 'uploaded_at',
                  'uploaded_by', 'latest_score']
        read_only_fields = fields

    def get_latest_score(self, obj) -> float | None:
        a = obj.analyses.order_by('-created_at').first()
        return a.score if a else None


class PolicyCreateSerializer(serializers.Serializer):
    source = serializers.ChoiceField(choices=PolicyDocument.SOURCE_CHOICES)
    url = serializers.URLField(required=False, allow_blank=True)
    text = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    file = serializers.FileField(required=False)


class PolicyAnalysisSerializer(serializers.ModelSerializer):
    class Meta:
        model = PolicyAnalysis
        fields = ['id', 'policy_document', 'analyzer', 'model_name', 'result_json', 'score', 'created_at']
        read_only_fields = fields
