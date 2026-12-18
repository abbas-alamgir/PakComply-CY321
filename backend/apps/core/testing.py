"""
Shared test fixtures used by the test suites of every app.

Keep builders small and explicit so each test reads on its own.
"""
from apps.compliance.models import Framework
from apps.integrations.models import Integration
from apps.tenancy.models import Tenant, User

TEST_PASSWORD = "securePassword123!"  # nosec B105 - fixture password for tests only


def make_full_scope_tenant(name="Indus Logistics Pvt Ltd", **overrides):
    """A controller+processor tenant with every scoping flag switched on."""
    fields = dict(
        name=name,
        role="both",
        significant_flag=True,
        handles_children=True,
        handles_sensitive=True,
        handles_critical=True,
        sends_data_abroad=True,
        uses_automated_decisions=True,
        processes_biometric_data=True,
        hosting_region="pk",
    )
    fields.update(overrides)
    return Tenant.objects.create(**fields)


def make_minimal_tenant(name="Karachi Tech Hub", **overrides):
    """A controller-only tenant with every scoping flag switched off."""
    fields = dict(
        name=name,
        role="controller",
        significant_flag=False,
        handles_children=False,
        handles_sensitive=False,
        handles_critical=False,
        sends_data_abroad=False,
        uses_automated_decisions=False,
        processes_biometric_data=False,
        hosting_region="pk",
    )
    fields.update(overrides)
    return Tenant.objects.create(**fields)


def make_user(tenant, username, role, **overrides):
    fields = dict(
        username=username,
        email=f"{username}@example.pk",
        password=TEST_PASSWORD,
        tenant=tenant,
        role=role,
        name=username.replace("_", " ").title(),
    )
    fields.update(overrides)
    return User.objects.create_user(**fields)


def make_pdpb_framework():
    return Framework.objects.create(
        code="pdpb-2023",
        name="Pakistan Personal Data Protection Bill",
        version="2023 Draft",
        status="draft",
        source_url="https://moitt.gov.pk/pdpb2023",
    )


def make_default_integrations(tenant):
    """Returns (aws, google_workspace, device_agent) integrations for a tenant."""
    aws = Integration.objects.create(
        tenant=tenant, type="aws", status="active",
    )
    idp = Integration.objects.create(
        tenant=tenant, type="google_workspace", status="active",
    )
    dev = Integration.objects.create(
        tenant=tenant, type="device_agent", status="active",
    )
    return aws, idp, dev


def enable_mfa(user):
    """Turn MFA on for a user and return the TOTP secret (for tests that sign in with a code)."""
    from apps.core.crypto import encrypt_str
    from apps.tenancy import services

    secret = services.new_mfa_secret()
    user.mfa_secret_enc = encrypt_str(secret)
    user.mfa_enabled = True
    user.save(update_fields=['mfa_secret_enc', 'mfa_enabled'])
    return secret


def make_member(tenant, role, email=None, **overrides):
    """A user who can use the API: admins and DPOs get MFA switched on."""
    email = email or f"{role}.{tenant.pk.hex[:6]}@example.pk"
    user = User.objects.create_user(
        username=email, email=email, password=TEST_PASSWORD, tenant=tenant, role=role,
        name=role.title(), **overrides,
    )
    if role in ("admin", "dpo"):
        enable_mfa(user)
    if role == "auditor":
        grant_auditor(user)
    return user


def grant_auditor(user, scope=None, days=30, **overrides):
    """An active auditor grant (Phase 8): without one an auditor sees nothing."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.portal.models import AuditorGrant

    fields = dict(tenant_id=user.tenant_id, user=user, scope=scope or ["all"],
                  starts_at=timezone.now() - timedelta(minutes=1), expires_at=timezone.now() + timedelta(days=days))
    fields.update(overrides)
    return AuditorGrant.all_objects.create(**fields)
