"""
Layers 4-5: compliance rulebooks and their evaluation.

Framework -> Requirement (statutory obligation) <-> Control (what the company does)
TestDefinition -> TestResult (automated evaluation) -> Task (remediation)
"""
import logging
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.core.conditions import ConditionError, evaluate_condition, scoping_context, validate_condition
from apps.core.managers import TenantManager

logger = logging.getLogger(__name__)


# -----------------------------------------------------------------------------
# Frameworks, Requirements & Controls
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
        'tenancy.Tenant',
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
        'tenancy.Tenant',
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

    def clean(self):
        super().clean()
        try:
            validate_condition(self.condition_expr)
        except ConditionError as exc:
            raise ValidationError({'condition_expr': str(exc)}) from exc

    def save(self, *args, **kwargs):
        # A rule with an invalid condition is rejected when it is saved or
        # loaded, never discovered at run time (BUILD_SPEC Section 8.1).
        try:
            validate_condition(self.condition_expr)
        except ConditionError as exc:
            raise ValidationError({'condition_expr': str(exc)}) from exc
        super().save(*args, **kwargs)

    def is_applicable_to_tenant(self, tenant) -> bool:
        """
        Whether this requirement is in scope for ``tenant``, using the safe
        condition evaluator (never ``eval()``). If a stored condition is
        somehow invalid, the rule is treated as applicable and the error is
        logged: an obligation is never hidden because of a bad condition.
        """
        if self.applies_to != 'both':
            if tenant.role != 'both' and self.applies_to != tenant.role:
                return False
        try:
            return evaluate_condition(self.condition_expr, scoping_context(tenant))
        except ConditionError:
            logger.error('Requirement %s has an invalid condition; treating it as applicable.', self.id)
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
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='controls')
    requirements = models.ManyToManyField(Requirement, related_name='controls', blank=True)
    code = models.CharField(max_length=50)  # e.g. 'C-BREACH-01', 'C-SEC-ENCRYPT'
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='technical')
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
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
# Tests, Results & Tasks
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
    Result states: pass, fail, needs_evidence, not_applicable, snoozed.
    """
    STATUS_CHOICES = [
        ('pass', 'Pass'),
        ('fail', 'Fail'),
        ('needs_evidence', 'Needs Evidence'),
        ('not_applicable', 'Not Applicable'),
        ('snoozed', 'Snoozed'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='test_results')
    test = models.ForeignKey(TestDefinition, on_delete=models.CASCADE, related_name='results')
    resource_id = models.CharField(max_length=100, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='needs_evidence')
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
        ('open', 'Open'),
        ('in_progress', 'In Progress'),
        ('done', 'Done'),
    ]

    PRIORITY_CHOICES = [
        ('high', 'High'),
        ('medium', 'Medium'),
        ('low', 'Low'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='tasks')
    source_type = models.CharField(max_length=50, default='test_result')  # 'test_result', 'gap', 'breach', 'dsr'
    source_id = models.CharField(max_length=100, blank=True, default='')
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_tasks'
    )
    due_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open')
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='medium')
    external_ticket_ref = models.CharField(max_length=100, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"Task: {self.title} [{self.status}]"
