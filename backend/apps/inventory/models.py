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
    agent_last_check = models.DateTimeField(null=True, blank=True)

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
