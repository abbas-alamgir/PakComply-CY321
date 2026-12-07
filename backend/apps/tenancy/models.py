"""
Phase 0 foundation: tenants (customer organisations), users and the audit log.
"""
import uuid

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.managers import TenantManager


class Tenant(models.Model):
    """
    Tenant represents a customer organisation.
    Carries statutory onboarding flags to power the scoping engine.
    """
    ROLE_CHOICES = [
        ('controller', 'Data Controller'),
        ('processor', 'Data Processor'),
        ('both', 'Both Controller and Processor'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255, unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='controller')
    significant_flag = models.BooleanField(
        default=False,
        help_text="Classed as significant data controller/processor by the Commission (s.5(4))"
    )
    handles_children = models.BooleanField(
        default=False,
        help_text="Processes personal data relating to children under 18 (s.14)"
    )
    handles_sensitive = models.BooleanField(
        default=False,
        help_text="Processes sensitive personal data under s.2(kk)"
    )
    handles_critical = models.BooleanField(
        default=False,
        help_text="Processes critical personal data under s.2(g)"
    )
    sends_data_abroad = models.BooleanField(
        default=False,
        help_text="Transfers personal data outside Pakistan (s.30-32)"
    )
    uses_automated_decisions = models.BooleanField(
        default=False,
        help_text="Applies automated decision-making or profiling (s.29(4)-(5))"
    )
    processes_biometric_data = models.BooleanField(
        default=False,
        help_text="Processes biometric data requiring special Commission permission (s.40(2)(c)(xii))"
    )
    hosting_region = models.CharField(
        max_length=50,
        default='pk',
        help_text="Default hosting region of tenant data infrastructure (e.g. 'pk')"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} ({self.role})"


class User(AbstractUser):
    """
    User accounts with strict role-based access control.
    Roles:
      - admin: Compliance Lead (Full tenant administrative access)
      - dpo: Data Protection Officer (Approvals, lawful review)
      - engineer: IT Staff / Technical operator (View & configure assets)
      - employee: Staff member (Policy acknowledgement)
      - auditor: External auditor (Strictly Read-Only access)
    """
    ROLE_CHOICES = [
        ('admin', 'Compliance Lead (Admin)'),
        ('dpo', 'Data Protection Officer (DPO)'),
        ('engineer', 'IT Staff (Engineer/Viewer)'),
        ('employee', 'Employee'),
        ('auditor', 'Auditor (Reviewer - Read-Only)'),
    ]

    STATUS_CHOICES = [
        ('active', 'Active'),
        ('inactive', 'Inactive'),
        ('suspended', 'Suspended'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='users',
        null=True,
        blank=True,
        help_text="Organisation this user belongs to. Null for platform superusers."
    )
    name = models.CharField(max_length=255, blank=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='engineer')
    mfa_enabled = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')

    @property
    def is_compliance_lead(self):
        return self.role == 'admin' or self.is_superuser

    @property
    def is_auditor(self):
        return self.role == 'auditor'

    @property
    def is_dpo(self):
        return self.role == 'dpo'

    @property
    def is_it_staff(self):
        return self.role == 'engineer'

    def __str__(self):
        tenant_name = self.tenant.name if self.tenant else "System"
        return f"{self.username} [{self.role}] - {tenant_name}"


class AuditLog(models.Model):
    """
    Append-only audit trail logging every action taken by staff and auditors.
    Immutability enforced at the database model layer.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='audit_logs',
        null=True,
        blank=True
    )
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_actions'
    )
    action = models.CharField(max_length=100)
    object_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=100)
    at = models.DateTimeField(auto_now_add=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-at']

    def delete(self, *args, **kwargs):
        raise ValidationError("AuditLog entries are append-only and cannot be deleted.")

    def save(self, *args, **kwargs):
        if not self._state.adding and AuditLog.objects.filter(pk=self.pk).exists():
            raise ValidationError("AuditLog entries are immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.at.isoformat()}] {self.actor} - {self.action} on {self.object_type}:{self.object_id}"
