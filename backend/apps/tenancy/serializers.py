from django.contrib.auth import password_validation
from django.db import transaction
from rest_framework import serializers

from apps.core.permissions import ALL_ROLES, MFA_REQUIRED_ROLES, mfa_setup_required

from .models import AuditLog, Invite, Tenant, User


class TenantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = [
            'id',
            'name',
            'sector',
            'size',
            'approx_data_subjects',
            'in_scope',
            'role',
            'significant_flag',
            'handles_children',
            'handles_sensitive',
            'handles_critical',
            'sends_data_abroad',
            'uses_automated_decisions',
            'processes_biometric_data',
            'hosting_region',
            'hosting_notes',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class OrganisationSerializer(serializers.ModelSerializer):
    """The organisation's basic details. Scoping flags are edited through /org/scope."""

    # Phase 8: optional AI rewording of recommendations, stored in settings_json.
    ai_rewording = serializers.BooleanField(required=False, write_only=True)
    ai_available = serializers.SerializerMethodField()

    class Meta:
        model = Tenant
        fields = ['id', 'name', 'sector', 'size', 'approx_data_subjects', 'onboarded_at', 'created_at',
                  'ai_rewording', 'ai_available']
        read_only_fields = ['id', 'onboarded_at', 'created_at']

    def get_ai_available(self, tenant) -> bool:
        from django.conf import settings
        return bool(getattr(settings, 'LLM_PROVIDER', ''))

    def to_representation(self, tenant):
        data = super().to_representation(tenant)
        data['ai_rewording'] = bool((tenant.settings_json or {}).get('ai_rewording'))
        return data

    def update(self, tenant, validated_data):
        if 'ai_rewording' in validated_data:
            tenant.settings_json = {**(tenant.settings_json or {}),
                                    'ai_rewording': validated_data.pop('ai_rewording')}
        return super().update(tenant, validated_data)


class MeSerializer(serializers.ModelSerializer):
    organisation = OrganisationSerializer(source='tenant', read_only=True)
    mfa_required = serializers.SerializerMethodField()
    mfa_setup_required = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'email', 'name', 'role', 'organisation', 'mfa_enabled',
                  'mfa_required', 'mfa_setup_required']

    def get_mfa_required(self, user) -> bool:
        return user.role in MFA_REQUIRED_ROLES

    def get_mfa_setup_required(self, user) -> bool:
        return mfa_setup_required(user)


class UserSerializer(serializers.ModelSerializer):
    """Users as shown to an organisation's admins. Never includes secrets."""

    class Meta:
        model = User
        fields = ['id', 'email', 'name', 'role', 'status', 'mfa_enabled', 'last_login', 'date_joined']
        read_only_fields = ['id', 'email', 'mfa_enabled', 'last_login', 'date_joined']

    def validate_role(self, value):
        if value not in ALL_ROLES:
            raise serializers.ValidationError('Unknown role.')
        return value

    def validate(self, attrs):
        user = self.instance
        if user is None:
            return attrs
        removing_admin = user.role == 'admin' and (
            attrs.get('role', 'admin') != 'admin' or attrs.get('status', 'active') != 'active'
        )
        if removing_admin:
            other_admins = User.objects.filter(
                tenant_id=user.tenant_id, role='admin', status='active', is_active=True,
            ).exclude(pk=user.pk)
            if not other_admins.exists():
                raise serializers.ValidationError(
                    'The organisation needs at least one active admin. Make someone else an admin first.'
                )
        return attrs


class AuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.ReadOnlyField(source='actor.email')

    class Meta:
        model = AuditLog
        fields = ['id', 'actor', 'actor_email', 'action', 'object_type', 'object_id',
                  'at', 'ip', 'request_id', 'details']
        read_only_fields = fields


class PasswordField(serializers.CharField):
    def __init__(self, **kwargs):
        kwargs.setdefault('write_only', True)
        kwargs.setdefault('trim_whitespace', False)
        kwargs.setdefault('style', {'input_type': 'password'})
        kwargs.setdefault('max_length', 256)
        super().__init__(**kwargs)


def _validate_new_password(password, user=None):
    try:
        password_validation.validate_password(password, user=user)
    except Exception as exc:  # django.core.exceptions.ValidationError
        raise serializers.ValidationError(list(getattr(exc, 'messages', [str(exc)]))) from exc
    return password


class RegisterOrganisationSerializer(serializers.Serializer):
    organisation_name = serializers.CharField(max_length=255)
    name = serializers.CharField(max_length=255)
    email = serializers.EmailField()
    password = PasswordField()

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            # Same wording as other sign-up problems; no hint about other organisations.
            raise serializers.ValidationError(
                'This email address cannot be used. Sign in instead, or use another address.'
            )
        return value

    def validate(self, attrs):
        candidate = User(email=attrs['email'], name=attrs['name'])
        try:
            _validate_new_password(attrs['password'], user=candidate)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({'password': exc.detail}) from exc
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        tenant = Tenant.objects.create(name=validated_data['organisation_name'].strip())
        user = User.objects.create_user(
            username=validated_data['email'],
            email=validated_data['email'],
            password=validated_data['password'],
            name=validated_data['name'].strip(),
            tenant=tenant,
            role='admin',
        )
        return user


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = PasswordField()


class MfaCodeSerializer(serializers.Serializer):
    code = serializers.CharField(required=False, allow_blank=True, max_length=12)
    recovery_code = serializers.CharField(required=False, allow_blank=True, max_length=32)

    def validate(self, attrs):
        if not attrs.get('code') and not attrs.get('recovery_code'):
            raise serializers.ValidationError('Enter the 6-digit code from your authenticator app, or a recovery code.')
        return attrs


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)
    password = PasswordField()


class InviteCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=ALL_ROLES)

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('Someone with this email address already has a PakComply account.')
        return value


class InviteSerializer(serializers.ModelSerializer):
    invited_by_email = serializers.ReadOnlyField(source='invited_by.email')
    status = serializers.SerializerMethodField()

    class Meta:
        model = Invite
        fields = ['id', 'email', 'role', 'status', 'expires_at', 'accepted_at', 'invited_by_email', 'created_at']
        read_only_fields = fields

    def get_status(self, invite) -> str:
        if invite.accepted_at:
            return 'accepted'
        if invite.revoked_at:
            return 'revoked'
        return 'pending' if invite.is_usable else 'expired'


class InviteAcceptSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=128)
    name = serializers.CharField(max_length=255)
    password = PasswordField()
