"""
Integration API shapes. The credential is write-only: it is validated,
encrypted and never returned (BUILD_SPEC 13.3). Only whitelisted, non-secret
options are accepted in config_json.
"""
import json

from django.core.validators import validate_email
from rest_framework import serializers

from .connectors.aws import REGION_RE, ROLE_RE
from .connectors.microsoft365 import TENANT_RE
from .models import ConnectorRun, Integration

MAX_CREDENTIAL_BYTES = 16 * 1024
REQUIRED = {
    'google_workspace': [('client_email', 'private_key')],
    'microsoft365': [('tenant_id', 'client_id', 'client_secret')],
    'aws': [('role_arn', 'external_id'), ('access_key_id', 'secret_access_key')],
}


def validate_credential(type_: str, value) -> dict:
    if not isinstance(value, dict):
        raise serializers.ValidationError('Paste the credential as a JSON object.')
    if len(json.dumps(value)) > MAX_CREDENTIAL_BYTES:
        raise serializers.ValidationError('The credential is too large.')
    options = REQUIRED.get(type_, [])
    if not any(all(isinstance(value.get(k), str) and value.get(k) for k in keys) for keys in options):
        wanted = ' or '.join(' + '.join(keys) for keys in options)
        raise serializers.ValidationError(f'This connector needs: {wanted}.')
    if type_ == 'microsoft365' and not TENANT_RE.match(value['tenant_id']):
        raise serializers.ValidationError('tenant_id is not a valid directory ID or domain.')
    if type_ == 'aws' and value.get('role_arn') and not ROLE_RE.match(value['role_arn']):
        raise serializers.ValidationError('role_arn is not a valid IAM role ARN.')
    if type_ == 'google_workspace' and 'PRIVATE KEY' not in value['private_key']:
        raise serializers.ValidationError('private_key must be the PEM key from the service account key file.')
    return value


def validate_config(value) -> dict:
    if not isinstance(value, dict):
        raise serializers.ValidationError('config_json must be an object.')
    unknown = set(value) - {'admin_email', 'max_admins', 'regions'}
    if unknown:
        raise serializers.ValidationError(f'Unknown options: {", ".join(sorted(unknown))}.')
    out = {}
    if value.get('admin_email'):
        try:
            validate_email(value['admin_email'])
        except Exception:
            raise serializers.ValidationError('admin_email is not a valid email address.') from None
        out['admin_email'] = value['admin_email']
    if value.get('max_admins') not in (None, ''):
        try:
            n = int(value['max_admins'])
        except (TypeError, ValueError):
            n = 0
        if not 1 <= n <= 1000:
            raise serializers.ValidationError('max_admins must be between 1 and 1000.')
        out['max_admins'] = n
    regions = value.get('regions') or []
    if regions:
        if not isinstance(regions, list) or len(regions) > 40 or not all(
                isinstance(r, str) and REGION_RE.match(r) for r in regions):
            raise serializers.ValidationError('regions must be a list of AWS region names such as ap-south-1.')
        out['regions'] = regions
    return out


class ConnectorRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConnectorRun
        fields = ['id', 'trigger', 'status', 'started_at', 'finished_at', 'summary_json', 'error']
        read_only_fields = fields


class IntegrationSerializer(serializers.ModelSerializer):
    type = serializers.ChoiceField(choices=[c for c in Integration.TYPE_CHOICES if c[0] in Integration.LIVE_TYPES])
    type_display = serializers.CharField(source='get_type_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    resources_count = serializers.IntegerField(source='resources.count', read_only=True)
    has_credential = serializers.BooleanField(read_only=True)
    health = serializers.CharField(read_only=True)
    credential = serializers.JSONField(write_only=True, required=False)
    enabled = serializers.BooleanField(write_only=True, required=False)
    last_run = serializers.SerializerMethodField()

    class Meta:
        model = Integration
        fields = [
            'id', 'type', 'type_display', 'status', 'status_display', 'health', 'schedule', 'has_credential',
            'credential', 'enabled', 'config_json', 'scopes', 'last_sync_at', 'last_run_at', 'last_error',
            'consecutive_failures', 'resources_count', 'last_run', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'status', 'scopes', 'last_sync_at', 'last_run_at', 'last_error',
                            'consecutive_failures', 'created_at', 'updated_at']

    def get_last_run(self, obj) -> dict | None:
        row = obj.runs.first()
        return ConnectorRunSerializer(row).data if row else None

    def validate_config_json(self, value):
        return validate_config(value)

    def validate(self, attrs):
        type_ = attrs.get('type') or getattr(self.instance, 'type', '')
        if self.instance is not None and 'type' in attrs and attrs['type'] != self.instance.type:
            raise serializers.ValidationError({'type': 'The connector type cannot be changed.'})
        if self.instance is None and 'credential' not in attrs:
            raise serializers.ValidationError({'credential': 'A read-only credential is required.'})
        if 'credential' in attrs:
            try:
                attrs['credential'] = validate_credential(type_, attrs['credential'])
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({'credential': exc.detail}) from None
        config = attrs.get('config_json', getattr(self.instance, 'config_json', {}) or {})
        if type_ == 'google_workspace' and not config.get('admin_email'):
            raise serializers.ValidationError({'config_json': 'Google Workspace needs admin_email (the super '
                                                              'admin the service account acts as).'})
        return attrs

    def _apply(self, instance, attrs):
        credential = attrs.pop('credential', None)
        enabled = attrs.pop('enabled', None)
        for k, v in attrs.items():
            setattr(instance, k, v)
        if credential is not None:
            instance.set_credential(json.dumps(credential))
            if instance.status in ('error', 'pending'):
                instance.status = 'pending'
        if enabled is False:
            instance.status = 'disabled'
        elif enabled is True and instance.status == 'disabled':
            if not instance.has_credential:
                raise serializers.ValidationError({'credential': 'Add a credential before enabling.'})
            instance.status = 'pending'
        instance.save()
        return instance

    def create(self, validated_data):
        instance = Integration(tenant=self.context['request'].user.tenant, status='pending',
                               type=validated_data.pop('type'))
        return self._apply(instance, validated_data)

    def update(self, instance, validated_data):
        validated_data.pop('type', None)
        return self._apply(instance, validated_data)


