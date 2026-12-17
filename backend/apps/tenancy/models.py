"""
Phase 0 foundation: tenants (customer organisations), users and the audit log.
"""
import hashlib
import secrets
import uuid
from datetime import timedelta

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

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

    SIZE_CHOICES = [
        ('1-10', '1-10 staff'),
        ('11-50', '11-50 staff'),
        ('51-250', '51-250 staff'),
        ('251-1000', '251-1000 staff'),
        ('1000+', 'More than 1000 staff'),
    ]

    SUBJECTS_CHOICES = [
        ('<1k', 'Fewer than 1,000 people'),
        ('1k-10k', '1,000 to 10,000 people'),
        ('10k-100k', '10,000 to 100,000 people'),
        ('>100k', 'More than 100,000 people'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Not unique: different organisations can share a name, and a uniqueness
    # check would let anyone probe which organisations use PakComply.
    name = models.CharField(max_length=255)
    sector = models.CharField(max_length=100, blank=True, default='')
    size = models.CharField(max_length=20, choices=SIZE_CHOICES, blank=True, default='')
    approx_data_subjects = models.CharField(max_length=20, choices=SUBJECTS_CHOICES, blank=True, default='')
    PRESENCE_CHOICES = [
        ('established', 'Established, registered or operating in Pakistan (s.3(1))'),
        ('foreign_targeting', 'Foreign, but serving or profiling people in Pakistan (s.3(2))'),
        ('none', 'Neither'),
    ]

    pakistan_presence = models.CharField(max_length=20, choices=PRESENCE_CHOICES, default='established')
    personal_use_only = models.BooleanField(
        default=False,
        help_text="Processes data only for personal or household purposes (exempt under s.34)"
    )
    # Derived from pakistan_presence and personal_use_only when the scope is saved.
    in_scope = models.BooleanField(
        default=True,
        help_text="False when the Bill does not apply (no Pakistan link, or purely household use)"
    )
    onboarded_at = models.DateTimeField(null=True, blank=True)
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
    hosting_notes = models.TextField(blank=True, default='')
    settings_json = models.JSONField(
        default=dict,
        blank=True,
        help_text="Per-organisation thresholds (maximum admins, patch window, evidence retention)"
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
    # Least privilege by default: new accounts are employees unless given a role.
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='employee')
    mfa_enabled = models.BooleanField(default=False)
    # TOTP secret, Fernet-encrypted (apps.core.crypto). Never returned by the API.
    mfa_secret_enc = models.TextField(blank=True, default='')
    # SHA-256 hashes of unused one-time recovery codes.
    mfa_recovery_codes = models.JSONField(default=list, blank=True)
    password_changed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')

    class Meta(AbstractUser.Meta):
        swappable = 'AUTH_USER_MODEL'
        constraints = [
            # Users sign in with their email address, so it must be unique
            # (case-insensitive) wherever it is set.
            models.UniqueConstraint(
                Lower('email'),
                condition=~Q(email=''),
                name='tenancy_user_email_unique_ci',
            ),
        ]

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
        # Users are deactivated, not deleted. RESTRICT stops a user deletion
        # from rewriting audit history, but still allows deleting a whole tenant.
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name='audit_actions'
    )
    action = models.CharField(max_length=100, db_index=True)
    object_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=100)
    at = models.DateTimeField(auto_now_add=True, db_index=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True, default='')
    request_id = models.CharField(max_length=64, blank=True, default='')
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


def hash_token(token: str) -> str:
    """SHA-256 of a high-entropy random token. Only the hash is stored."""
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


class Invite(models.Model):
    """An invitation for someone to join an organisation with a given role."""

    VALID_FOR = timedelta(days=7)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='invites')
    email = models.EmailField()
    role = models.CharField(max_length=20, choices=User.ROLE_CHOICES)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    invited_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='invites_sent')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-created_at']

    @classmethod
    def issue(cls, *, tenant, email, role, invited_by):
        """Create an invite and return (invite, raw token). The raw token is shown once."""
        token = secrets.token_urlsafe(32)
        invite = cls.objects.create(
            tenant=tenant,
            email=email.strip().lower(),
            role=role,
            token_hash=hash_token(token),
            expires_at=timezone.now() + cls.VALID_FOR,
            invited_by=invited_by,
        )
        return invite, token

    @property
    def is_usable(self) -> bool:
        return self.accepted_at is None and self.revoked_at is None and self.expires_at > timezone.now()

    def __str__(self):
        return f"Invite {self.email} [{self.role}] - {self.tenant.name}"
