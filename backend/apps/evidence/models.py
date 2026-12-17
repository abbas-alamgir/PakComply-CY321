"""
Layer 7: Evidence Vault (write-once / immutable).
"""
import hashlib
import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.core.managers import TenantManager


class Evidence(models.Model):
    """
    Immutable, write-once evidence record linked to controls, tests, or documents.
    Every evidence upload calculates a SHA-256 fingerprint.
    Updates and deletions are strictly forbidden to ensure audit integrity.
    """
    SOURCE_CHOICES = [
        ('auto', 'Automated Collection'),
        ('upload', 'Manual Upload'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='evidence_records')
    # RESTRICT, not CASCADE / SET_NULL: deleting a control or test result must
    # never delete or rewrite evidence. Deleting a whole tenant still works.
    control = models.ForeignKey(
        'compliance.Control',
        on_delete=models.RESTRICT,
        related_name='evidence_records',
        null=True,
        blank=True
    )
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default='upload')
    test_result = models.ForeignKey(
        'compliance.TestResult',
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name='evidence_items'
    )
    requirement = models.ForeignKey(
        'compliance.Requirement', on_delete=models.RESTRICT, null=True, blank=True, related_name='evidence_records',
    )
    assessment = models.ForeignKey(
        'compliance.Assessment', on_delete=models.RESTRICT, null=True, blank=True, related_name='evidence_records',
    )
    task = models.ForeignKey(
        'compliance.Task', on_delete=models.RESTRICT, null=True, blank=True, related_name='evidence_records',
    )
    title = models.CharField(max_length=255, blank=True, default='')
    uploaded_by = models.ForeignKey(
        'tenancy.User', on_delete=models.PROTECT, null=True, blank=True, related_name='+',
    )
    document_id = models.CharField(max_length=100, blank=True, default='')
    file = models.FileField(upload_to='evidence/%Y/%m/%d/', null=True, blank=True)
    file_name = models.CharField(max_length=255, blank=True, default='')
    file_size = models.IntegerField(default=0)
    mime_type = models.CharField(max_length=100, blank=True, default='application/octet-stream')
    captured_at = models.DateTimeField(default=timezone.now)
    hash = models.CharField(max_length=64)  # SHA-256 hex digest
    retention_until = models.DateTimeField(null=True, blank=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-captured_at']
        verbose_name_plural = 'evidence'

    def delete(self, *args, **kwargs):
        raise ValidationError("Evidence records are immutable and write-once; deletion is forbidden.")

    def save(self, *args, **kwargs):
        if not self._state.adding and Evidence.objects.filter(pk=self.pk).exists():
            raise ValidationError("Evidence records are immutable and write-once; modification is forbidden.")

        if self.file and not self.hash:
            hasher = hashlib.sha256()
            for chunk in self.file.chunks():
                hasher.update(chunk)
            self.hash = hasher.hexdigest()
            if not self.file_size:
                self.file_size = self.file.size
            if not self.file_name:
                self.file_name = self.file.name

        super().save(*args, **kwargs)

    def __str__(self):
        return f"Evidence {self.file_name or self.id} ({self.hash[:8]}...) - Tenant {self.tenant_id}"
