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
    # The loader bumps ``revision`` whenever the rulebook content changes, and
    # ``version`` becomes "<base>.<revision>". Every result records it.
    revision = models.PositiveIntegerField(default=0)
    content_hash = models.CharField(max_length=64, blank=True, default='')
    name_ur = models.CharField(max_length=255, blank=True, default='')
    definitions_json = models.JSONField(default=list, blank=True)
    drafting_notes_json = models.JSONField(default=list, blank=True)
    loaded_at = models.DateTimeField(null=True, blank=True)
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

    PENALTY_TIER_CHOICES = [
        ('T1', 'T1: no stated fine'),
        ('T2', 'T2: security (s.49, s.23(4), s.50(1))'),
        ('T3', 'T3: unlawful processing (s.48(1))'),
        ('T4', 'T4: sensitive data (s.48(2))'),
        ('T5', 'T5: critical data (s.48(3))'),
    ]

    CHECK_TYPES = (
        'scope', 'attestation', 'data', 'document', 'questionnaire', 'website', 'policy', 'config', 'clock',
    )

    AREA_CHOICES = [
        ('scope', 'Scope'),
        ('processing', 'Data Processing & Lawfulness'),
        ('policy', 'Privacy Policy & Notice'),
        ('consent', 'Consent Management'),
        ('retention', 'Data Retention & Disposal'),
        ('security', 'Security Safeguards'),
        ('rights', 'Data Subject Rights'),
        ('breach', 'Breach Management'),
        ('transfer', 'Cross-Border Transfer'),
        ('children', 'Children Data Protection'),
        ('sensitive', 'Sensitive & Critical Data'),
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
    plain_text = models.TextField()
    check_types = models.JSONField(default=list, blank=True)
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
    penalty_tier = models.CharField(max_length=2, choices=PENALTY_TIER_CHOICES, blank=True, default='')
    penalty_amount_usd = models.PositiveIntegerField(null=True, blank=True)
    commission_defined = models.BooleanField(
        default=False,
        help_text="True if specific standards are left for NCPDP Commission regulations"
    )
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES, default='high')
    area = models.CharField(max_length=50, choices=AREA_CHOICES, default='security')
    order = models.PositiveIntegerField(default=0)
    # A person checks each rule against the Bill text in docs/legal/ (BUILD_SPEC 7.1).
    verified = models.BooleanField(default=False)
    verified_by = models.CharField(max_length=255, blank=True, default='')
    verified_at = models.DateTimeField(null=True, blank=True)
    legal_review_note = models.TextField(blank=True, default='')
    # Rules removed from the YAML are deactivated, never deleted: old results point to them.
    active = models.BooleanField(default=True)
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
        if not self.active or not tenant.in_scope:
            return False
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
    # Null for the global controls loaded from seed/controls.yaml; a tenant may add its own.
    tenant = models.ForeignKey(
        'tenancy.Tenant', on_delete=models.CASCADE, related_name='controls', null=True, blank=True,
    )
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
        constraints = [
            models.UniqueConstraint(fields=['tenant', 'code'], name='control_unique_code_per_tenant'),
            models.UniqueConstraint(
                fields=['code'], condition=models.Q(tenant__isnull=True), name='control_unique_global_code',
            ),
        ]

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
        ('data', 'Data Check'),
        ('clock', 'Deadline Clock Check'),
        ('document', 'Document Check'),
        ('questionnaire', 'Questionnaire Answer'),
        ('attestation', 'Attestation Check'),
        ('policy', 'Privacy Policy Check'),
        ('website', 'Website Check'),
        ('device', 'Device Check'),
    ]

    SEVERITY_CHOICES = [
        ('critical', 'Critical'),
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
    # How long a result stays current before the rule engine stops trusting it.
    freshness_hours = models.PositiveIntegerField(default=24)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.code}: {self.name} ({self.kind})"


class TestResult(models.Model):
    """
    Result of evaluating an automated test definition for a tenant resource.
    Result states: pass, fail, partial, needs_evidence, not_applicable,
    pending_commission, snoozed.
    """
    STATUS_CHOICES = [
        ('pass', 'Pass'),
        ('fail', 'Fail'),
        ('partial', 'Partial'),
        ('needs_evidence', 'Needs Evidence'),
        ('not_applicable', 'Not Applicable'),
        ('pending_commission', 'Pending Commission'),
        ('snoozed', 'Snoozed'),
    ]

    SOURCE_CHOICES = [
        ('automatic', 'Automatic check'),
        ('questionnaire', 'Questionnaire answer'),
        ('attestation', 'Attestation'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='test_results')
    test = models.ForeignKey(TestDefinition, on_delete=models.CASCADE, related_name='results')
    assessment = models.ForeignKey(
        'compliance.Assessment', on_delete=models.CASCADE, related_name='test_results', null=True, blank=True,
    )
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default='automatic')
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
        ('accepted_risk', 'Accepted risk'),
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
    # Set when the task is closed as an accepted risk (BUILD_SPEC 10.1).
    exception = models.ForeignKey(
        'compliance.TestException', on_delete=models.SET_NULL, null=True, blank=True, related_name='tasks',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"Task: {self.title} [{self.status}]"


# -----------------------------------------------------------------------------
# Assessments & Questionnaire (BUILD_SPEC 6.3, 6.4, 8.2)
# -----------------------------------------------------------------------------

class Assessment(models.Model):
    """
    One run of the questionnaire against one framework version. Completing it
    freezes its answers and results; the next one starts from a copy.
    """
    STATUS_CHOICES = [
        ('in_progress', 'In progress'),
        ('completed', 'Completed'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='assessments')
    framework = models.ForeignKey(Framework, on_delete=models.PROTECT, related_name='assessments')
    framework_version = models.CharField(max_length=50)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='in_progress')
    started_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)
    scope_snapshot_json = models.JSONField(default=dict, blank=True)
    readiness_pct = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    weighted_score = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-started_at']
        constraints = [
            models.UniqueConstraint(
                fields=['tenant'], condition=models.Q(status='in_progress'),
                name='assessment_one_in_progress_per_tenant',
            ),
        ]

    def __str__(self):
        return f"Assessment {self.framework_version} [{self.status}]"


class Question(models.Model):
    """A global questionnaire question, loaded from seed/questionnaire.yaml."""

    GROUP_CHOICES = [
        ('governance', 'Governance'),
        ('consent', 'Lawful basis and consent'),
        ('notice', 'Notice'),
        ('retention', 'Retention'),
        ('security', 'Security'),
        ('vendors', 'Vendors'),
        ('breach', 'Breach'),
        ('rights', 'Rights'),
        ('children', 'Children'),
        ('sensitive', 'Sensitive and critical data'),
        ('transfers', 'Transfers'),
    ]

    ANSWER_TYPE_CHOICES = [
        ('yes_no_partial_na', 'Yes / no / partial / not applicable'),
        ('text', 'Text'),
        ('number', 'Number'),
        ('choice', 'Choice'),
    ]

    code = models.CharField(max_length=30, primary_key=True)  # e.g. 'Q-SEC-01'
    framework = models.ForeignKey(Framework, on_delete=models.CASCADE, related_name='questions')
    requirements = models.ManyToManyField(Requirement, related_name='questions', blank=True)
    test = models.OneToOneField(
        TestDefinition, on_delete=models.PROTECT, related_name='question', null=True, blank=True,
        help_text='The questionnaire test whose results this question produces.',
    )
    group = models.CharField(max_length=20, choices=GROUP_CHOICES)
    order = models.PositiveIntegerField(default=0)
    text_en = models.TextField()
    text_ur = models.TextField()
    help_text_en = models.TextField(blank=True, default='')
    help_text_ur = models.TextField(blank=True, default='')
    answer_type = models.CharField(max_length=30, choices=ANSWER_TYPE_CHOICES, default='yes_no_partial_na')
    choices = models.JSONField(default=list, blank=True)
    evidence_required = models.BooleanField(default=False)
    auto_check_test_code = models.CharField(max_length=50, blank=True, default='')
    condition_expr = models.CharField(max_length=255, blank=True, default='')
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'code']

    def save(self, *args, **kwargs):
        try:
            validate_condition(self.condition_expr)
        except ConditionError as exc:
            raise ValidationError({'condition_expr': str(exc)}) from exc
        super().save(*args, **kwargs)

    def is_applicable_to_tenant(self, tenant) -> bool:
        """Shown only when its own condition matches and at least one of its rules applies."""
        if not self.active or not tenant.in_scope:
            return False
        try:
            if not evaluate_condition(self.condition_expr, scoping_context(tenant)):
                return False
        except ConditionError:
            logger.error('Question %s has an invalid condition; showing it.', self.code)
        rules = list(self.requirements.all())
        return not rules or any(r.is_applicable_to_tenant(tenant) for r in rules)

    def __str__(self):
        return f"{self.code}: {self.text_en[:60]}"


class Answer(models.Model):
    """An organisation's answer to one question within one assessment."""

    YES_NO_VALUES = ('yes', 'no', 'partial', 'na')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='answers')
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='answers')
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name='answers')
    value = models.CharField(max_length=2000)
    comment = models.TextField(blank=True, default='')
    evidence = models.ManyToManyField('evidence.Evidence', related_name='answers', blank=True)
    answered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    answered_at = models.DateTimeField(default=timezone.now)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['assessment', 'question'], name='answer_one_per_question'),
        ]

    def __str__(self):
        return f"{self.question_id} = {self.value}"


class RecommendationTemplate(models.Model):
    """
    Remediation wording for a requirement (and optionally one test), loaded from
    seed/recommendations.yaml. Phase 2 fills the placeholders for each finding.
    """
    EFFORT_CHOICES = [('low', 'Low'), ('medium', 'Medium'), ('high', 'High')]

    code = models.CharField(max_length=50, primary_key=True)
    requirement = models.ForeignKey(
        Requirement, on_delete=models.CASCADE, related_name='recommendation_templates',
    )
    test_code = models.CharField(max_length=50, blank=True, default='')
    text_en = models.TextField()
    text_ur = models.TextField(blank=True, default='')
    bill_reference = models.CharField(max_length=100)
    effort = models.CharField(max_length=10, choices=EFFORT_CHOICES, default='medium')
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.code


# -----------------------------------------------------------------------------
# Phase 2: findings, risk, recommendations, exceptions, documents (BUILD_SPEC 6.7, 6.8)
# -----------------------------------------------------------------------------

FINDING_STATUS_CHOICES = [
    ('pass', 'Pass'),
    ('partial', 'Partial'),
    ('needs_evidence', 'Needs evidence'),
    ('fail', 'Fail'),
    ('pending_commission', 'Pending Commission'),
]
RISK_BAND_CHOICES = [('low', 'Low'), ('medium', 'Medium'), ('high', 'High'), ('critical', 'Critical')]


class Finding(models.Model):
    """One applicable requirement's status and risk in one assessment (rule engine output)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='findings')
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='findings')
    requirement = models.ForeignKey(Requirement, on_delete=models.PROTECT, related_name='findings')
    status = models.CharField(max_length=20, choices=FINDING_STATUS_CHOICES)
    impact = models.PositiveSmallIntegerField()
    likelihood = models.PositiveSmallIntegerField()
    exposure = models.DecimalField(max_digits=3, decimal_places=1)
    risk_score = models.DecimalField(max_digits=4, decimal_places=1)
    risk_band = models.CharField(max_length=10, choices=RISK_BAND_CHOICES)
    rationale = models.TextField(blank=True, default='')
    mismatch = models.BooleanField(default=False)
    evaluated_at = models.DateTimeField(default=timezone.now)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-risk_score', 'requirement__order']
        constraints = [
            models.UniqueConstraint(fields=['assessment', 'requirement'], name='finding_one_per_requirement'),
        ]


    def __str__(self):
        return f'{self.requirement_id}: {self.status} ({self.risk_band})'

class Recommendation(models.Model):
    PRIORITY_CHOICES = [('p1', 'P1'), ('p2', 'P2'), ('p3', 'P3')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='recommendations')
    finding = models.OneToOneField(Finding, on_delete=models.CASCADE, related_name='recommendation')
    text = models.TextField()
    bill_reference = models.CharField(max_length=100)
    priority = models.CharField(max_length=2, choices=PRIORITY_CHOICES)
    effort = models.CharField(max_length=10, choices=RecommendationTemplate.EFFORT_CHOICES, default='medium')
    suggested_due_days = models.PositiveIntegerField()

    objects = TenantManager()
    all_objects = models.Manager()


    def __str__(self):
        return f'{self.priority} {self.bill_reference}'

class Mismatch(models.Model):
    """An answer that claims more than an automatic check observed (BUILD_SPEC 9.2 step 5)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='mismatches')
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='mismatches')
    requirement = models.ForeignKey(Requirement, on_delete=models.PROTECT, related_name='+')
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name='+')
    claimed_value = models.CharField(max_length=20)
    observed_status = models.CharField(max_length=20)
    observed_summary = models.TextField(blank=True, default='')
    source_test_results = models.ManyToManyField(TestResult, related_name='+', blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    objects = TenantManager()
    all_objects = models.Manager()


    def __str__(self):
        return f'{self.question_id}: claimed {self.claimed_value}, observed {self.observed_status}'

class TestException(models.Model):
    """
    An approved, time-limited exception: while active, matching results count as
    ``snoozed``. Approved by an admin or DPO who is not the requester; at most 12 months.
    """
    MAX_DAYS = 366

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='test_exceptions')
    test = models.ForeignKey(TestDefinition, on_delete=models.CASCADE, related_name='exceptions')
    resource_id = models.CharField(max_length=100, blank=True, default='')  # blank: every resource
    reason = models.TextField()
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='+',
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    def is_active(self, at=None) -> bool:
        at = at or timezone.now()
        return self.approved_at is not None and self.expires_at > at


    def __str__(self):
        return f'Exception for {self.test_id} until {self.expires_at:%Y-%m-%d}'

class Document(models.Model):
    TYPE_CHOICES = [
        ('policy', 'Policy'), ('notice', 'Notice'), ('contract', 'Contract'),
        ('training', 'Training'), ('procedure', 'Procedure'), ('report', 'Report'),
    ]
    STATUS_CHOICES = [('draft', 'Draft'), ('approved', 'Approved'), ('retired', 'Retired')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='documents')
    type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    title = models.CharField(max_length=255)
    version = models.CharField(max_length=30, default='1.0')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    controls = models.ManyToManyField(Control, related_name='documents', blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    file = models.FileField(upload_to='documents/%Y/%m/', null=True, blank=True)
    file_name = models.CharField(max_length=255, blank=True, default='')
    hash = models.CharField(max_length=64, blank=True, default='')
    requires_acceptance = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['title', '-created_at']


    def __str__(self):
        return f'{self.title} v{self.version} [{self.status}]'

class PolicyAcceptance(models.Model):
    """A user's acceptance of an approved document. Insert only."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='policy_acceptances')
    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name='acceptances')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    accepted_at = models.DateTimeField(default=timezone.now)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['document', 'user'], name='acceptance_once_per_user')]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Policy acceptances cannot be changed.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Policy acceptances cannot be deleted.')

    def __str__(self):
        return f'{self.user_id} accepted {self.document_id}'
