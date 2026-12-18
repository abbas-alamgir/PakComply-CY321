"""Website scans (BUILD_SPEC 6.6, 8.6)."""
import uuid

from django.conf import settings
from django.db import models

from apps.core.managers import TenantManager


class WebsiteScan(models.Model):
    STATUS_CHOICES = [('running', 'Running'), ('done', 'Done'), ('failed', 'Failed')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='website_scans')
    urls = models.JSONField(default=list)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='running')
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    result_json = models.JSONField(default=dict, blank=True)
    child_directed = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f'Website scan {self.started_at:%Y-%m-%d} ({self.status})'
