"""AuditorGrant, TrustPage and TenantDeletion (BUILD_SPEC 6.10 and 13.9)."""
import uuid

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.managers import TenantManager

SLUG_RE = r'^[a-z0-9](?:[a-z0-9-]{1,48}[a-z0-9])$'


class AuditorGrant(models.Model):
    """Time-limited read access for one auditor. An auditor with no active grant sees nothing."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='auditor_grants')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='auditor_grants')
    # ["all"] or a list of assessment IDs.
    scope = models.JSONField(default=list)
    starts_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Grant {self.user_id} until {self.expires_at:%Y-%m-%d}'

    @staticmethod
    def active_q(now=None) -> Q:
        now = now or timezone.now()
        return Q(revoked_at__isnull=True, starts_at__lte=now, expires_at__gt=now)

    @property
    def state(self) -> str:
        now = timezone.now()
        if self.revoked_at:
            return 'revoked'
        if self.starts_at > now:
            return 'scheduled'
        return 'active' if self.expires_at > now else 'expired'

    @property
    def is_all(self) -> bool:
        return 'all' in (self.scope or [])


class TrustPage(models.Model):
    """Public and read-only: only the controls the tenant chooses, never evidence files."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.OneToOneField('tenancy.Tenant', on_delete=models.CASCADE, related_name='trust_page')
    enabled = models.BooleanField(default=False)
    slug = models.CharField(max_length=50, unique=True, validators=[RegexValidator(SLUG_RE)])
    published_controls = models.ManyToManyField('compliance.Control', related_name='+', blank=True)
    contact_email = models.EmailField(blank=True, default='')
    headline = models.CharField(max_length=200, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f'Trust page {self.slug}'


class TenantDeletion(models.Model):
    """A scheduled deletion of the whole organisation (BUILD_SPEC 13.9): data removed within 30 days."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.OneToOneField('tenancy.Tenant', on_delete=models.CASCADE, related_name='deletion')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                     related_name='+')
    requested_at = models.DateTimeField(auto_now_add=True)
    scheduled_for = models.DateTimeField()
    purged_at = models.DateTimeField(null=True, blank=True)

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f'Deletion of {self.tenant_id} on {self.scheduled_for:%Y-%m-%d}'
