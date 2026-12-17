"""Breaches, data subject requests and alerts (BUILD_SPEC 6.9, 10.4, 11)."""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.managers import TenantManager

# Grounds the Bill allows for refusing a request (s.18 access, s.22 correction).
REFUSAL_GROUNDS = [
    ('identity_not_verified', 'Requester identity could not be verified'),
    ('insufficient_information', 'Not enough information to find the data'),
    ('third_party_data', 'Would disclose another person\'s data without consent'),
    ('prohibited_by_law', 'Disclosure or correction is prohibited by law'),
    ('court_order', 'Prevented by a court order'),
    ('confidential_commercial', 'Would reveal confidential commercial information'),
    ('correction_not_accurate', 'The requested correction is not accurate (s.22)'),
    ('repetitive_or_unreasonable', 'Repeated or unreasonable request'),
]


class Breach(models.Model):
    STATUS_CHOICES = [('open', 'Open'), ('notified', 'Notified'), ('closed', 'Closed')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='breaches')
    reference = models.CharField(max_length=30)
    detected_at = models.DateTimeField()
    aware_at = models.DateTimeField()
    # Must not hold personal data values (the API rejects obvious ones).
    description = models.TextField()
    data_categories = models.ManyToManyField('inventory.DataCategory', blank=True, related_name='breaches')
    approx_subjects = models.PositiveIntegerField(null=True, blank=True)
    approx_records = models.PositiveIntegerField(null=True, blank=True)
    consequences = models.TextField(blank=True, default='')
    measures = models.TextField(blank=True, default='')
    commission_notified_at = models.DateTimeField(null=True, blank=True)
    subjects_notified_at = models.DateTimeField(null=True, blank=True)
    delay_reason = models.TextField(blank=True, default='')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='open')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='+')
    notification_approved_at = models.DateTimeField(null=True, blank=True)
    notification_approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                                 blank=True, related_name='+')
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-aware_at']
        constraints = [models.UniqueConstraint(fields=['tenant', 'reference'], name='breach_unique_reference')]

    def __str__(self):
        return f"{self.reference} ({self.status})"


class DataSubjectRequest(models.Model):
    TYPE_CHOICES = [
        ('access', 'Access'), ('correction', 'Correction'), ('erasure', 'Erasure'),
        ('withdraw_consent', 'Withdraw consent'), ('object', 'Damage or distress notice'),
        ('portability', 'Portability'), ('automated_decision', 'Automated decision'), ('grievance', 'Grievance'),
    ]
    STATUS_CHOICES = [
        ('open', 'Open'), ('extended', 'Extended'), ('completed', 'Completed'), ('refused', 'Refused'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='data_subject_requests')
    reference = models.CharField(max_length=30)  # never the requester's identity
    type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    received_at = models.DateTimeField(default=timezone.now)
    due_at = models.DateTimeField()
    extended_due_at = models.DateTimeField(null=True, blank=True)
    extension_reason = models.TextField(blank=True, default='')
    commission_notified_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='open')
    outcome = models.TextField(blank=True, default='')
    refusal_reason = models.CharField(max_length=40, choices=REFUSAL_GROUNDS, blank=True, default='')
    closed_at = models.DateTimeField(null=True, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-received_at']
        constraints = [models.UniqueConstraint(fields=['tenant', 'reference'], name='dsr_unique_reference')]

    @property
    def effective_due_at(self):
        return self.extended_due_at or self.due_at

    def __str__(self):
        return f"{self.reference} {self.type} ({self.status})"


ALERT_TYPES = [
    ('clock', 'Deadline clock'), ('check_failed', 'Check changed to fail'), ('mismatch', 'New mismatch'),
    ('device_stale', 'Device stale'), ('connector_error', 'Connector error'),
    ('evidence_expiring', 'Evidence expiring'),
]


class Alert(models.Model):
    SEVERITY_CHOICES = [('info', 'Info'), ('warning', 'Warning'), ('critical', 'Critical')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='alerts')
    type = models.CharField(max_length=30, choices=ALERT_TYPES)
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES, default='warning')
    title = models.CharField(max_length=255)
    message = models.TextField(blank=True, default='')
    object_type = models.CharField(max_length=50, blank=True, default='')
    object_id = models.CharField(max_length=100, blank=True, default='')
    # Raising the same alert twice is a no-op: one row per key.
    dedupe_key = models.CharField(max_length=200)
    created_at = models.DateTimeField(default=timezone.now)
    read_by = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='read_alerts')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['tenant', 'dedupe_key'], name='alert_unique_key')]

    def __str__(self):
        return f"{self.type}: {self.title}"


class AlertPreference(models.Model):
    """Which alert types a user receives by email. No row means all types."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='+')
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='alert_preference')
    email_types = models.JSONField(default=list, blank=True)

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"Alert email preferences of {self.user_id}"
