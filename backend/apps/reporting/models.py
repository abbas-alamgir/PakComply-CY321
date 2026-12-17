import uuid

from django.conf import settings
from django.db import models

from apps.core.managers import TenantManager


class Report(models.Model):
    """A generated PDF report, stored with its SHA-256 hash (BUILD_SPEC 10.3)."""

    LANGUAGE_CHOICES = [('en', 'English'), ('ur', 'Urdu')]
    STATUS_CHOICES = [('pending', 'Pending'), ('ready', 'Ready'), ('failed', 'Failed')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='reports')
    assessment = models.ForeignKey('compliance.Assessment', on_delete=models.CASCADE, related_name='reports')
    language = models.CharField(max_length=2, choices=LANGUAGE_CHOICES, default='en')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    file = models.FileField(upload_to='reports/', blank=True)
    sha256 = models.CharField(max_length=64, blank=True, default='')
    size_bytes = models.PositiveIntegerField(default=0)
    page_count = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=255, blank=True, default='')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Report {self.language} for {self.assessment_id} ({self.status})"
