import hashlib
import json
import uuid
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


# -----------------------------------------------------------------------------
# Multi-Tenancy Base & Managers
# -----------------------------------------------------------------------------

class TenantQuerySet(models.QuerySet):
    """Ensures queries can be strictly isolated by tenant_id."""

    def for_tenant(self, tenant):
        if tenant is None:
            return self.none()
        tenant_id = tenant.id if hasattr(tenant, 'id') else tenant
        return self.filter(tenant_id=tenant_id)


class TenantManager(models.Manager):
    """Default manager for tenant-scoped models."""

    def get_queryset(self):
        return TenantQuerySet(self.model, using=self._db)

    def for_tenant(self, tenant):
        return self.get_queryset().for_tenant(tenant)


# -----------------------------------------------------------------------------
# 6.1 Tenancy & Access Models
# -----------------------------------------------------------------------------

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


# -----------------------------------------------------------------------------
# 6.2 Layer 1 & Layer 3: Integrations and Assets
# -----------------------------------------------------------------------------

class Integration(models.Model):
    """
    Layer 1: Connector configuration per external system.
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
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='integrations')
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


class Resource(models.Model):
    """
    Layer 3: Canonical Resource Store.
    Normalizer converts raw provider responses into this standardized schema.
    """
    TYPE_CHOICES = [
        ('cloud_account', 'Cloud Account'),
        ('storage', 'Storage Bucket / Object Store'),
        ('database', 'Database Instance / Cluster'),
        ('vm', 'Virtual Machine / Server'),
        ('user_account', 'Identity / User Account'),
        ('device', 'Employee Device / Laptop'),
        ('repo', 'Code Repository'),
        ('vendor_app', 'Vendor / Third-Party App'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='resources')
    integration = models.ForeignKey(
        Integration,
        on_delete=models.CASCADE,
        related_name='resources',
        null=True,
        blank=True
    )
    type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    external_id = models.CharField(
        max_length=255,
        help_text="Unique external identifier (e.g. ARN, email, serial number)"
    )
    name = models.CharField(max_length=255, blank=True, default='')
    owner_user_id = models.CharField(max_length=100, blank=True, default='')
    region = models.CharField(max_length=50, blank=True, default='')
    tags = models.JSONField(default=dict, blank=True)
    state_json = models.JSONField(
        default=dict,
        blank=True,
        help_text="Canonical normalized configuration metadata"
    )
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        unique_together = ('tenant', 'type', 'external_id')
        ordering = ['-last_seen']

    def record_snapshot(self, new_state_json):
        """
        Records a ResourceSnapshot only if the state has changed (diff-based storage).
        Returns a tuple (snapshot, created_bool).
        """
        canonical_str = json.dumps(new_state_json, sort_keys=True)
        new_hash = hashlib.sha256(canonical_str.encode('utf-8')).hexdigest()

        latest_snapshot = self.snapshots.first()
        if latest_snapshot and latest_snapshot.state_hash == new_hash:
            # Unchanged: update timestamp only
            self.last_seen = timezone.now()
            self.save(update_fields=['last_seen'])
            return latest_snapshot, False

        self.state_json = new_state_json
        self.last_seen = timezone.now()
        self.save(update_fields=['state_json', 'last_seen'])

        snapshot = ResourceSnapshot.objects.create(
            resource=self,
            state_hash=new_hash,
            state_json=new_state_json,
        )
        return snapshot, True

    def __str__(self):
        return f"[{self.type}] {self.name or self.external_id} ({self.tenant.name})"


class ResourceSnapshot(models.Model):
    """
    Diff-based historical configuration snapshot.
    Written only when the canonical state changes.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    resource = models.ForeignKey(Resource, on_delete=models.CASCADE, related_name='snapshots')
    taken_at = models.DateTimeField(default=timezone.now)
    state_hash = models.CharField(
        max_length=64,
        help_text="SHA-256 fingerprint of state_json for change detection"
    )
    state_json = models.JSONField(default=dict)

    class Meta:
        ordering = ['-taken_at']

    def save(self, *args, **kwargs):
        if not self.state_hash and self.state_json is not None:
            canonical_str = json.dumps(self.state_json, sort_keys=True)
            self.state_hash = hashlib.sha256(canonical_str.encode('utf-8')).hexdigest()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Snapshot of {self.resource.name} at {self.taken_at.isoformat()} ({self.state_hash[:8]})"


class Person(models.Model):
    """
    HR Personnel record for tracking background checks, onboarding and training status.
    """
    EMPLOYMENT_CHOICES = [
        ('active', 'Active'),
        ('terminated', 'Terminated'),
        ('contractor', 'Contractor'),
        ('leave', 'On Leave'),
    ]

    TRAINING_CHOICES = [
        ('completed', 'Completed'),
        ('pending', 'Pending'),
        ('overdue', 'Overdue'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='personnel')
    user = models.OneToOneField(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='person_profile'
    )
    name = models.CharField(max_length=255)
    email = models.EmailField()
    employment_status = models.CharField(max_length=20, choices=EMPLOYMENT_CHOICES, default='active')
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    training_status = models.CharField(max_length=20, choices=TRAINING_CHOICES, default='pending')
    background_check_doc_id = models.CharField(max_length=100, blank=True, default='')

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"{self.name} ({self.email}) - {self.employment_status}"


class Device(models.Model):
    """
    Workstation/laptop device monitored by the device agent (osquery).
    PDPB s.9(2)(b) equipment security.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='devices')
    person = models.ForeignKey(
        Person,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='devices'
    )
    serial_number = models.CharField(max_length=100, blank=True, default='')
    hostname = models.CharField(max_length=255, blank=True, default='')
    os = models.CharField(max_length=50)  # macOS, Windows, Linux
    os_version = models.CharField(max_length=50)
    disk_encrypted = models.BooleanField(default=False)
    screen_lock = models.BooleanField(default=False)
    agent_last_check = models.DateTimeField(null=True, blank=True)

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"{self.hostname} ({self.os}) - DiskEnc: {self.disk_encrypted}"


# -----------------------------------------------------------------------------
# 6.6 Privacy Operations: Data Stores
# -----------------------------------------------------------------------------

class DataStore(models.Model):
    """
    Physical or cloud storage location for personal data.
    Enforces residency rules under s.31(2) and encryption safeguards under s.9(2)(a).
    """
    CLASSIFICATION_CHOICES = [
        ('unclassified', 'Unclassified'),
        ('ordinary', 'Ordinary Personal Data'),
        ('sensitive', 'Sensitive (s.2(kk))'),
        ('critical', 'Critical Personal Data (s.2(g))'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='data_stores')
    resource = models.ForeignKey(
        Resource,
        on_delete=models.CASCADE,
        related_name='data_stores',
        null=True,
        blank=True
    )
    name = models.CharField(max_length=255)
    region = models.CharField(max_length=50, default='pk')
    in_pakistan = models.BooleanField(default=True)
    encrypted_at_rest = models.BooleanField(default=False)
    classification_status = models.CharField(
        max_length=20,
        choices=CLASSIFICATION_CHOICES,
        default='unclassified'
    )

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"DataStore: {self.name} ({self.region}) - {self.classification_status}"


# -----------------------------------------------------------------------------
# 6.3 Frameworks, Requirements & Controls
# -----------------------------------------------------------------------------

class Framework(models.Model):
    """
    A compliance rulebook (e.g. PDPB 2023 Draft, PKCERT 2025 Advisory).
    Versioned so rules can change without changing platform code.
    """
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('enacted', 'Enacted'),
        ('advisory', 'Advisory'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='frameworks',
        null=True,
        blank=True,
        help_text="Tenant that created this framework. Null for global system frameworks."
    )
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=255)
    version = models.CharField(max_length=50)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    source_url = models.URLField(blank=True, default='')
    effective_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} ({self.version})"


class Requirement(models.Model):
    """
    An individual statutory or advisory obligation loaded from Part 8.
    """
    APPLIES_CHOICES = [
        ('controller', 'Controller Only'),
        ('processor', 'Processor Only'),
        ('both', 'Both Controller & Processor'),
    ]

    SEVERITY_CHOICES = [
        ('high', 'High'),
        ('medium', 'Medium'),
        ('low', 'Low'),
    ]

    AREA_CHOICES = [
        ('processing', 'Data Processing & Lawfulness'),
        ('policy', 'Privacy Policy & Notice'),
        ('consent', 'Consent Management'),
        ('retention', 'Data Retention & Disposal'),
        ('security', 'Security Safeguards'),
        ('rights', 'Data Subject Rights'),
        ('breach', 'Breach Management'),
        ('transfer', 'Cross-Border Transfer'),
        ('children', 'Children Data Protection'),
        ('exemptions', 'Exemptions'),
        ('governance', 'Governance & Registration'),
    ]

    id = models.CharField(max_length=50, primary_key=True)  # e.g. 'R-5.1', 'R-13.1'
    framework = models.ForeignKey(
        Framework,
        on_delete=models.CASCADE,
        related_name='requirements'
    )
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='requirements',
        null=True,
        blank=True
    )
    ref = models.CharField(max_length=50)        # e.g. 's.5(1)', 's.13(1)'
    section = models.CharField(max_length=50)    # e.g. 's.5', 's.13'
    title = models.CharField(max_length=255)
    summary = models.TextField()
    applies_to = models.CharField(max_length=20, choices=APPLIES_CHOICES, default='both')
    condition_expr = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text="Python expression evaluated against Tenant scoping flags (e.g. handles_children)"
    )
    deadline_spec = models.CharField(
        max_length=100,
        blank=True,
        default='',
        help_text="Statutory deadline (e.g. '72h', '30d+14d', '14d', '21d')"
    )
    penalty_spec = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text="Statutory penalty reference under s.48-50 (e.g. 'USD 50,000')"
    )
    commission_defined = models.BooleanField(
        default=False,
        help_text="True if specific standards are left for NCPDP Commission regulations"
    )
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES, default='high')
    area = models.CharField(max_length=50, choices=AREA_CHOICES, default='security')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def is_applicable_to_tenant(self, tenant: Tenant) -> bool:
        """Evaluates whether this requirement is in scope for the given tenant."""
        if self.applies_to != 'both':
            if tenant.role != 'both' and self.applies_to != tenant.role:
                return False

        if not self.condition_expr:
            return True

        allowed_context = {
            'role': tenant.role,
            'significant_flag': tenant.significant_flag,
            'handles_children': tenant.handles_children,
            'handles_sensitive': tenant.handles_sensitive,
            'handles_critical': tenant.handles_critical,
            'sends_data_abroad': tenant.sends_data_abroad,
            'uses_automated_decisions': tenant.uses_automated_decisions,
            'processes_biometric_data': tenant.processes_biometric_data,
            'hosting_region': tenant.hosting_region,
        }
        try:
            return bool(eval(self.condition_expr, {"__builtins__": {}}, allowed_context))
        except Exception:
            return True

    def __str__(self):
        return f"{self.id} ({self.ref}): {self.title}"


class Control(models.Model):
    """
    A practical measure a company takes to satisfy one or more requirements.
    Can be technical, process, document-based, or human attestation.
    """
    TYPE_CHOICES = [
        ('technical', 'Technical Safeguard'),
        ('process', 'Process / SOP'),
        ('document', 'Document / Policy'),
        ('attestation', 'Human Attestation'),
    ]

    STATUS_CHOICES = [
        ('passing', 'Passing'),
        ('needs_evidence', 'Needs Evidence'),
        ('failing', 'Failing'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='controls')
    requirements = models.ManyToManyField(Requirement, related_name='controls', blank=True)
    code = models.CharField(max_length=50)  # e.g. 'C-BREACH-01', 'C-SEC-ENCRYPT'
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='technical')
    owner = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_controls'
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='needs_evidence')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        unique_together = ('tenant', 'code')

    def __str__(self):
        return f"{self.code} - {self.name} [{self.status}]"


# -----------------------------------------------------------------------------
# 6.4 Tests & Results
# -----------------------------------------------------------------------------

class TestDefinition(models.Model):
    """
    Automated check specification that evaluates Resources or privacy ops records.
    """
    KIND_CHOICES = [
        ('config', 'Configuration Check'),
        ('data_model', 'Data-Model Check'),
        ('clock', 'Deadline Clock Check'),
        ('document', 'Document Check'),
        ('attestation', 'Attestation Check'),
    ]

    SEVERITY_CHOICES = [
        ('high', 'High'),
        ('medium', 'Medium'),
        ('low', 'Low'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    controls = models.ManyToManyField(Control, related_name='tests', blank=True)
    code = models.CharField(max_length=50, unique=True)  # e.g. 'T-XB-01', 'T-BREACH-01'
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='config')
    target_type = models.CharField(max_length=50)       # e.g. 'DataStore', 'Breach', 'Resource'
    logic_ref = models.CharField(max_length=100)         # Python callable / test function path
    schedule = models.CharField(max_length=50, default='hourly')
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES, default='high')
    remediation_text = models.TextField(blank=True, default='')
    version = models.CharField(max_length=20, default='1.0')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.code}: {self.name} ({self.kind})"


class TestResult(models.Model):
    """
    Result of evaluating an automated test definition for a tenant resource.
    Five result states: pass, fail, needs_data, not_applicable, snoozed.
    """
    STATUS_CHOICES = [
        ('pass', 'Pass'),
        ('fail', 'Fail'),
        ('needs_data', 'Needs Data'),
        ('not_applicable', 'Not Applicable'),
        ('snoozed', 'Snoozed'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='test_results')
    test = models.ForeignKey(TestDefinition, on_delete=models.CASCADE, related_name='results')
    resource_id = models.CharField(max_length=100, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='needs_data')
    evaluated_at = models.DateTimeField(default=timezone.now)
    detail_json = models.JSONField(default=dict, blank=True)
    snapshot_id = models.CharField(max_length=100, null=True, blank=True)
    framework_version = models.CharField(max_length=50, blank=True, default='')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-evaluated_at']

    def __str__(self):
        return f"{self.test.code} on {self.resource_id or 'global'} -> {self.status}"


class Task(models.Model):
    """
    Remediation action item created automatically upon test failure or compliance gap.
    """
    STATUS_CHOICES = [
        ('todo', 'To Do'),
        ('in_progress', 'In Progress'),
        ('done', 'Done'),
    ]

    PRIORITY_CHOICES = [
        ('high', 'High'),
        ('medium', 'Medium'),
        ('low', 'Low'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='tasks')
    source_type = models.CharField(max_length=50, default='test_result')  # 'test_result', 'gap', 'breach', 'dsr'
    source_id = models.CharField(max_length=100, blank=True, default='')
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    assignee = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_tasks'
    )
    due_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='todo')
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='medium')
    external_ticket_ref = models.CharField(max_length=100, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"Task: {self.title} [{self.status}]"


# -----------------------------------------------------------------------------
# 6.5 Evidence Vault (Write-Once / Immutable)
# -----------------------------------------------------------------------------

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
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='evidence_records')
    control = models.ForeignKey(
        Control,
        on_delete=models.CASCADE,
        related_name='evidence_records',
        null=True,
        blank=True
    )
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default='upload')
    test_result = models.ForeignKey(
        TestResult,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='evidence_items'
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
