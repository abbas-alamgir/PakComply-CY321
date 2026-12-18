from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from apps.compliance.models import Assessment, Control
from apps.core import rls
from apps.tenancy.models import User

from .models import AuditorGrant, TrustPage

MAX_GRANT_DAYS = 365


class AuditorGrantSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.none())
    user_email = serializers.EmailField(source='user.email', read_only=True)
    granted_by_email = serializers.EmailField(source='granted_by.email', read_only=True, default='')
    state = serializers.CharField(read_only=True)
    scope = serializers.ListField(child=serializers.CharField(max_length=40), min_length=1, max_length=50)

    class Meta:
        model = AuditorGrant
        fields = ['id', 'user', 'user_email', 'scope', 'starts_at', 'expires_at', 'granted_by_email',
                  'revoked_at', 'state', 'created_at']
        read_only_fields = ['revoked_at', 'created_at']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        tenant_id = getattr(getattr(request, 'user', None), 'tenant_id', None)
        if tenant_id is None:  # schema generation
            return
        self.fields['user'].queryset = User.objects.filter(tenant_id=tenant_id, role='auditor')

    def validate_scope(self, value):
        if 'all' in value:
            return ['all']
        tenant_id = self.context['request'].user.tenant_id
        try:
            found = {str(pk) for pk in Assessment.objects.for_tenant(tenant_id).filter(pk__in=value)
                     .values_list('pk', flat=True)}
        except Exception as exc:  # a malformed UUID
            raise serializers.ValidationError('Use "all" or assessment IDs of this organisation.') from exc
        if found != set(value):
            raise serializers.ValidationError('Use "all" or assessment IDs of this organisation.')
        return sorted(found)

    def validate(self, attrs):
        starts = attrs.get('starts_at') or timezone.now()
        expires = attrs['expires_at']
        if expires <= starts:
            raise serializers.ValidationError({'expires_at': 'The grant must end after it starts.'})
        if expires - starts > timedelta(days=MAX_GRANT_DAYS):
            raise serializers.ValidationError({'expires_at': f'A grant can last at most {MAX_GRANT_DAYS} days.'})
        if expires <= timezone.now():
            raise serializers.ValidationError({'expires_at': 'The end date is in the past.'})
        attrs['starts_at'] = starts
        return attrs


class TrustPageSerializer(serializers.ModelSerializer):
    published_controls = serializers.SlugRelatedField(slug_field='code', many=True, queryset=Control.objects.none())
    public_url = serializers.SerializerMethodField()

    class Meta:
        model = TrustPage
        fields = ['enabled', 'slug', 'headline', 'contact_email', 'published_controls', 'updated_at', 'public_url']
        read_only_fields = ['updated_at']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        tenant_id = getattr(getattr(request, 'user', None), 'tenant_id', None)
        if tenant_id is None:  # schema generation
            return
        self.fields['published_controls'].child_relation.queryset = (
            Control.objects.filter(tenant__isnull=True) | Control.objects.filter(tenant_id=tenant_id))

    def get_public_url(self, obj) -> str:
        return f'/trust/{obj.slug}' if obj.enabled else ''

    def validate_slug(self, value):
        value = value.lower()
        qs = TrustPage.all_objects.filter(slug=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        # Slugs are unique across all organisations and public anyway, so this yes/no
        # check looks past row-level security (which would hide other tenants' pages).
        with rls.rls_bypass():
            taken = qs.exists()
        if taken:
            raise serializers.ValidationError('This address is taken.')
        return value


class DeletionRequestSerializer(serializers.Serializer):
    confirm_name = serializers.CharField(max_length=255)
