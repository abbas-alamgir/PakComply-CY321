"""
Shared test fixtures used by the test suites of every app.

Keep builders small and explicit so each test reads on its own.
"""
from apps.compliance.models import Framework
from apps.integrations.models import Integration
from apps.tenancy.models import Tenant, User

TEST_PASSWORD = "securePassword123!"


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
        tenant=tenant, type="aws", credential_ref="AWS_SECRET_KEY", status="active",
    )
    idp = Integration.objects.create(
        tenant=tenant, type="google_workspace", credential_ref="GOOGLE_ADMIN_KEY", status="active",
    )
    dev = Integration.objects.create(
        tenant=tenant, type="device_agent", credential_ref="OSQUERY_KEY", status="active",
    )
    return aws, idp, dev
