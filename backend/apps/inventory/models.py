"""
Layers 2-3: canonical resource store with diff-based snapshots, plus the
domain asset tables (people, devices, data stores) the normalizer keeps in sync.
"""
import hashlib
import json
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.managers import TenantManager


class Resource(models.Model):
    """
    Canonical Resource Store.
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
        ('website', 'Website'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='resources')
    integration = models.ForeignKey(
        'integrations.Integration',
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
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='personnel')
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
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
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='devices')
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
    agent_last_check = models.DateTimeField(null=True, blank=True,
                                            help_text='Last report (the spec calls it last_seen).')
    # Phase 6: the PakComply agent (BUILD_SPEC 6.6, 8.9). Only the token's hash is stored.
    agent_version = models.CharField(max_length=30, blank=True, default='')
    agent_token_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    state_json = models.JSONField(default=dict, blank=True)
    owner_email = models.EmailField(null=True, blank=True)
    enrolled_at = models.DateTimeField(null=True, blank=True)
    retired_at = models.DateTimeField(null=True, blank=True)

    @property
    def resource_id(self) -> str:
        """External id of this device's canonical Resource (and its TestResults)."""
        return f'agent:{self.pk}'

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"{self.hostname} ({self.os}) - DiskEnc: {self.disk_encrypted}"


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
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='data_stores')
    resource = models.ForeignKey(
        Resource,
        on_delete=models.CASCADE,
        related_name='data_stores',
        null=True,
        blank=True
    )
    KIND_CHOICES = [
        ('database', 'Database'), ('bucket', 'Bucket'), ('file_share', 'File share'),
        ('saas', 'SaaS'), ('paper', 'Paper'), ('other', 'Other'),
    ]
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='other')
    provider = models.CharField(max_length=50, blank=True, default='')
    region = models.CharField(max_length=50, default='pk')
    country = models.CharField(max_length=2, blank=True, default='')  # ISO 3166-1 alpha-2
    # Unknown is allowed (BUILD_SPEC 6.5).
    in_pakistan = models.BooleanField(null=True, default=None)
    encrypted_at_rest = models.BooleanField(null=True, default=None)
    location_attested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    location_attested_at = models.DateTimeField(null=True, blank=True)
    classification_status = models.CharField(
        max_length=20,
        choices=CLASSIFICATION_CHOICES,
        default='unclassified'
    )

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"DataStore: {self.name} ({self.region}) - {self.classification_status}"


class DataCategory(models.Model):
    """
    A kind of personal data (BUILD_SPEC 6.5). The global list (tenant null)
    comes from seed/data_categories.yaml; an organisation may add its own.
    """
    DATA_CLASS_CHOICES = [
        ('ordinary', 'Ordinary personal data'),
        ('sensitive', 'Sensitive personal data (s.2(kk))'),
        ('critical', 'Critical personal data (s.2(g))'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        'tenancy.Tenant', on_delete=models.CASCADE, related_name='data_categories', null=True, blank=True,
    )
    code = models.CharField(max_length=50)
    name = models.CharField(max_length=255)
    name_ur = models.CharField(max_length=255, blank=True, default='')
    data_class = models.CharField(max_length=20, choices=DATA_CLASS_CHOICES, default='ordinary')
    sensitive_type = models.CharField(max_length=50, blank=True, default='')
    concerns_children = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['tenant', 'code'], name='datacategory_unique_code_per_tenant'),
            models.UniqueConstraint(
                fields=['code'], condition=models.Q(tenant__isnull=True), name='datacategory_unique_global_code',
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.data_class})"


class ProviderRegion(models.Model):
    """Maps a cloud provider region to a country (seed/region_country_map.yaml)."""

    provider = models.CharField(max_length=30)  # aws, gcp, azure
    region = models.CharField(max_length=50)
    country = models.CharField(max_length=2)  # ISO 3166-1 alpha-2
    city = models.CharField(max_length=100, blank=True, default='')

    class Meta:
        ordering = ['provider', 'region']
        constraints = [
            models.UniqueConstraint(fields=['provider', 'region'], name='providerregion_unique'),
        ]

    @property
    def in_pakistan(self) -> bool:
        return self.country == 'PK'

    def __str__(self):
        return f"{self.provider}:{self.region} -> {self.country}"


# --- Phase 3: ROPA, vendors, transfers, notice register (BUILD_SPEC 6.5) -------------

LEGAL_BASIS_CHOICES = [
    ('consent', 'Consent'), ('contract', 'Contract'), ('pre_contract', 'Steps before a contract'),
    ('legal_obligation', 'Legal obligation'), ('medical_public_health', 'Medical or public health'),
    ('vital_interests', 'Vital interests'), ('court_order', 'Court order'),
    ('legitimate_interest', 'Legitimate interest'), ('statutory_function', 'Statutory function'),
]


class Vendor(models.Model):
    ROLE_CHOICES = [('processor', 'Processor'), ('third_party', 'Third party'), ('recipient', 'Recipient')]
    NOTICE_SOURCE_CHOICES = [('analyzer', 'Policy analyzer'), ('manual', 'Manual')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='vendors')
    name = models.CharField(max_length=255)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='processor')
    country = models.CharField(max_length=2, blank=True, default='')
    handles_personal_data = models.BooleanField(default=True)
    contract_evidence = models.ForeignKey(
        'evidence.Evidence', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    security_review_evidence = models.ForeignKey(
        'evidence.Evidence', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    last_review_at = models.DateTimeField(null=True, blank=True)
    listed_in_notice = models.BooleanField(null=True, default=None)
    listed_in_notice_source = models.CharField(max_length=10, choices=NOTICE_SOURCE_CHOICES, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.role})"


class ProcessingActivity(models.Model):
    """One row of the record of processing activities (ROPA)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='processing_activities')
    name = models.CharField(max_length=255)
    purpose = models.TextField(blank=True, default='')
    legal_basis = models.CharField(max_length=30, choices=LEGAL_BASIS_CHOICES, blank=True, default='')
    legal_basis_note = models.TextField(blank=True, default='')
    categories = models.ManyToManyField(DataCategory, blank=True, related_name='activities')
    data_stores = models.ManyToManyField(DataStore, blank=True, related_name='activities')
    vendors = models.ManyToManyField(Vendor, blank=True, related_name='activities')
    subject_types = models.JSONField(default=list, blank=True)
    retention_period_days = models.PositiveIntegerField(null=True, blank=True)
    retention_mechanism = models.CharField(max_length=255, blank=True, default='')
    cross_border = models.BooleanField(default=False)
    destination_countries = models.JSONField(default=list, blank=True)
    children_data = models.BooleanField(default=False)
    age_verification = models.BooleanField(default=False)
    parental_consent = models.BooleanField(default=False)
    automated_decisions = models.BooleanField(default=False)
    explicit_consent_obtained = models.BooleanField(default=False)
    sensitive_condition = models.CharField(max_length=100, blank=True, default='')
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    @property
    def highest_data_class(self) -> str:
        classes = {c.data_class for c in self.categories.all()}
        for c in ('critical', 'sensitive'):
            if c in classes:
                return c
        return 'ordinary'


class CrossBorderTransfer(models.Model):
    BASIS_CHOICES = [
        ('adequacy', 'Adequate protection'), ('explicit_consent', 'Explicit consent'),
        ('binding_contract', 'Binding contract'), ('commission_permission', 'Commission permission'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='transfers')
    activity = models.ForeignKey(ProcessingActivity, on_delete=models.CASCADE, related_name='transfers')
    vendor = models.ForeignKey(Vendor, on_delete=models.SET_NULL, null=True, blank=True, related_name='transfers')
    destination_country = models.CharField(max_length=2)
    data_class = models.CharField(max_length=20, choices=DataCategory.DATA_CLASS_CHOICES, default='ordinary')
    basis = models.CharField(max_length=30, choices=BASIS_CHOICES, blank=True, default='')
    evidence = models.ForeignKey('evidence.Evidence', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.activity_id} -> {self.destination_country} ({self.basis or 'no basis'})"


class PolicyDocument(models.Model):
    """One version of the published privacy notice: together they are the notice register."""

    SOURCE_CHOICES = [('upload', 'Upload'), ('url', 'URL'), ('paste', 'Pasted text')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='policy_documents')
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES)
    url = models.URLField(max_length=500, blank=True, default='')
    file_ref = models.CharField(max_length=255, blank=True, default='')
    text = models.TextField()
    text_hash = models.CharField(max_length=64)
    language = models.CharField(max_length=20, blank=True, default='')
    version = models.PositiveIntegerField(default=1)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='+')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-version']

    def save(self, *args, **kwargs):
        self.text_hash = hashlib.sha256(self.text.encode('utf-8')).hexdigest()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Privacy notice v{self.version} ({self.source})"


class PolicyAnalysis(models.Model):
    ANALYZER_CHOICES = [('llm', 'AI'), ('keyword', 'Keywords')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenancy.Tenant', on_delete=models.CASCADE, related_name='policy_analyses')
    policy_document = models.ForeignKey(PolicyDocument, on_delete=models.CASCADE, related_name='analyses')
    analyzer = models.CharField(max_length=10, choices=ANALYZER_CHOICES)
    model_name = models.CharField(max_length=100, blank=True, default='')
    result_json = models.JSONField(default=dict)
    score = models.FloatField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.analyzer} analysis of {self.policy_document_id}: {self.score:.2f}"
