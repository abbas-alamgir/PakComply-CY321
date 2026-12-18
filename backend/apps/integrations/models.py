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
        ('disabled', 'Disabled'),
    ]

    SCHEDULE_CHOICES = [('daily', 'Daily'), ('manual', 'Only when run by hand')]

    # Connectors with a real implementation (Phase 7); the rest are sample data only.
    LIVE_TYPES = ('google_workspace', 'microsoft365', 'aws')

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
    schedule = models.CharField(max_length=10, choices=SCHEDULE_CHOICES, default='daily')
    last_sync_at = models.DateTimeField(null=True, blank=True, help_text='Last successful run.')
    last_run_at = models.DateTimeField(null=True, blank=True, help_text='Last attempt, successful or not.')
    consecutive_failures = models.PositiveIntegerField(default=0)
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

    @property
    def health(self) -> str:
        """ok | stale (no success for 2 days) | error | disabled | not_run."""
        from datetime import timedelta

        from django.utils import timezone

        if self.status == 'disabled':
            return 'disabled'
        if self.status == 'error':
            return 'error'
        if self.last_sync_at is None:
            return 'not_run'
        if self.last_sync_at < timezone.now() - timedelta(days=2):
            return 'stale'
        return 'ok'

    def __str__(self):
        return f"{self.get_type_display()} ({self.tenant.name}) - {self.status}"


class ConnectorRun(models.Model):
    """
    One connector run (BUILD_SPEC 4.2 step 2): what was read, as raw metadata
    JSON, plus the outcome. Never holds the credential.
    """
    STATUS_CHOICES = [('running', 'Running'), ('success', 'Success'), ('error', 'Error')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='connector_runs')
    integration = models.ForeignKey(Integration, on_delete=models.CASCADE, related_name='runs')
    trigger = models.CharField(max_length=10, choices=[('schedule', 'Schedule'), ('manual', 'Run now')],
                               default='schedule')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='running')
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    raw_json = models.JSONField(default=list, blank=True)
    summary_json = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default='')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f"{self.integration.type} run {self.started_at:%Y-%m-%d %H:%M} ({self.status})"
