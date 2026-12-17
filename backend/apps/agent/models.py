"""Agent enrolment codes (BUILD_SPEC 6.6). Only the code's hash is stored."""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.managers import TenantManager


class AgentEnrollCode(models.Model):
    """A code an admin or engineer gives to staff so the agent can enrol: 24 hours, limited uses."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='agent_enroll_codes')
    code_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    max_uses = models.PositiveIntegerField(default=10)
    uses = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Enrolment code {self.pk} ({self.uses}/{self.max_uses})'

    @property
    def is_usable(self) -> bool:
        return self.uses < self.max_uses and self.expires_at > timezone.now()
