"""
Layer 1: connector configuration per external system.
"""
import uuid

from django.db import models

from apps.core.crypto import decrypt_str, encrypt_str
from apps.core.managers import TenantManager


class Integration(models.Model):
    """
    Connector configuration per external system.
    The read-only credential is stored only Fernet-encrypted (``credential_enc``);
    it is never returned by the API and never logged (BUILD_SPEC Section 13.3).
    """
    TYPE_CHOICES = [
        ('aws', 'Amazon Web Services'),
        ('gcp', 'Google Cloud Platform'),
        ('azure', 'Microsoft Azure'),
        ('google_workspace', 'Google Workspace'),
        ('microsoft365', 'Microsoft 365'),
        ('entra_id', 'Microsoft Entra ID'),
        ('okta', 'Okta'),
        ('device_agent', 'Device Agent (osquery)'),
        ('db_scanner', 'Database Scanner'),
    ]

    STATUS_CHOICES = [
        ('active', 'Active'),
        ('inactive', 'Inactive'),
        ('error', 'Error'),
        ('pending', 'Pending Setup'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='integrations')
    type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    credential_enc = models.TextField(
        blank=True,
        default='',
        help_text="Fernet-encrypted read-only credential. Never shown, returned or logged."
    )
    config_json = models.JSONField(default=dict, blank=True)
    scopes = models.JSONField(default=list, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    def set_credential(self, secret: str) -> None:
        self.credential_enc = encrypt_str(secret)

    def get_credential(self) -> str:
        return decrypt_str(self.credential_enc)

    @property
    def has_credential(self) -> bool:
        return bool(self.credential_enc)

    def __str__(self):
        return f"{self.get_type_display()} ({self.tenant.name}) - {self.status}"
