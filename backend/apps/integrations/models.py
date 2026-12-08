"""
Layer 1: connector configuration per external system.
"""
import uuid

from django.db import models

from apps.core.managers import TenantManager


class Integration(models.Model):
    """
    Connector configuration per external system.
    Credentials reference environment variables or secrets vault, never stored in plaintext.
    """
    TYPE_CHOICES = [
        ('aws', 'Amazon Web Services'),
        ('gcp', 'Google Cloud Platform'),
        ('azure', 'Microsoft Azure'),
        ('google_workspace', 'Google Workspace'),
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
    credential_ref = models.CharField(
        max_length=255,
        help_text="Environment variable name or Vault key path (never raw secrets in DB)"
    )
    scopes = models.JSONField(default=list, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"{self.get_type_display()} ({self.tenant.name}) - {self.status}"
