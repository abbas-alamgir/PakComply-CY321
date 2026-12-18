from typing import Any

from apps.inventory.models import Resource
from apps.tenancy.models import Tenant


def check_storage_encryption(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """
    T-CLD-S3-ENC (PDPB s.9(2)(a)):
    Verifies storage buckets (e.g. S3) have server-side encryption enabled at rest.
    """
    if resource.type != "storage":
        return "not_applicable", {"reason": "Resource is not a storage bucket"}

    state = resource.state_json or {}
    encrypted = state.get("encrypted", False)
    enc_type = state.get("encryption_type", "None")
    if encrypted is None:
        return "needs_evidence", {"message": f"Could not read the encryption setting of '{resource.name}'."}

    if encrypted:
        return "pass", {
            "message": f"Storage bucket '{resource.name}' is encrypted at rest using {enc_type}.",
            "encryption_type": enc_type,
        }
    return "fail", {
        "message": f"Storage bucket '{resource.name}' is NOT encrypted at rest.",
        "remediation": "Enable AES256 or KMS encryption in bucket properties.",
    }


def check_storage_no_public(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """
    T-CLD-S3-PUBLIC (PDPB s.9(2)(a)):
    Verifies storage buckets strictly block public read and write access.
    """
    if resource.type != "storage":
        return "not_applicable", {"reason": "Resource is not a storage bucket"}

    state = resource.state_json or {}
    blocked = state.get("public_access_blocked", False)

    if state.get("policy_public"):
        return "fail", {
            "message": f"Storage bucket '{resource.name}' has a bucket policy that makes it public.",
            "remediation": "Remove the public statements from the bucket policy and turn on Block Public Access.",
        }
    if blocked is None:
        return "needs_evidence", {"message": f"Could not read the public access settings of '{resource.name}'."}
    if blocked:
        return "pass", {
            "message": f"Storage bucket '{resource.name}' has public access block enforced.",
        }
    return "fail", {
        "message": f"Storage bucket '{resource.name}' allows public access or lacks block settings.",
        "remediation": "Enable 'Block Public Access' setting immediately.",
    }


def check_database_encryption(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """
    T-CLD-RDS-ENC (PDPB s.9(2)(a)):
    Verifies database storage volume and backups are encrypted at rest.
    """
    if resource.type != "database":
        return "not_applicable", {"reason": "Resource is not a database"}

    state = resource.state_json or {}
    encrypted = state.get("storage_encrypted", False)

    if encrypted:
        return "pass", {
            "message": f"Database '{resource.name}' storage encryption is enabled.",
            "engine": state.get("engine", "unknown"),
        }
    return "fail", {
        "message": f"Database '{resource.name}' storage is unencrypted.",
        "remediation": "Enable KMS storage encryption on database instance or replica.",
    }


def check_mfa_enforcement(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """
    T-IDP-MFA-ALL (PDPB s.9(2)(c)):
    Ensures employee identity accounts enforce Multi-Factor Authentication.
    """
    if resource.type != "user_account":
        return "not_applicable", {"reason": "Resource is not an identity user account"}

    state = resource.state_json or {}
    mfa = state.get("mfa_enabled", False)
    if state.get("status", "active") != "active":
        return "not_applicable", {"reason": "Suspended accounts cannot sign in"}
    if mfa is None:
        return "needs_evidence", {"message": f"MFA registration of '{resource.owner_user_id}' is unknown."}

    if mfa:
        return "pass", {
            "message": f"User '{resource.owner_user_id}' has Multi-Factor Authentication enabled.",
        }
    return "fail", {
        "message": f"User '{resource.owner_user_id}' does NOT have MFA enabled.",
        "remediation": "Require MFA enrollment in Google Workspace / Entra ID security settings.",
    }


def check_offboarding(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """
    T-IDP-INACTIVE-90 (PDPB s.9(2)(c)):
    Verifies that inactive user accounts (> 90 days without login) are deactivated.
    """
    if resource.type != "user_account":
        return "not_applicable", {"reason": "Resource is not an identity user account"}

    state = resource.state_json or {}
    days_inactive = state.get("days_since_last_login", 0)
    status = state.get("status", "active")

    if status != "active":
        return "pass", {"message": f"Inactive account '{resource.owner_user_id}' is deactivated."}
    if days_inactive is None:  # never signed in: judge by account age
        days_inactive = state.get("created_days_ago")
        if days_inactive is None:
            return "needs_evidence", {"message": f"Last sign-in of '{resource.owner_user_id}' is unknown."}

    if days_inactive > 90:
        return "fail", {
            "message": (
                f"User '{resource.owner_user_id}' has been inactive for {days_inactive} days "
                "without deprovisioning."
            ),
            "remediation": "Suspend or remove dormant employee account.",
        }
    return "pass", {"message": f"User '{resource.owner_user_id}' logged in within the last 90 days."}


def check_laptop_disk_encryption(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """
    T-DEV-DISK-ENC (PDPB s.9(2)(b)):
    Ensures employee laptops/workstations have full disk encryption enabled (FileVault/BitLocker).
    """
    if resource.type != "device":
        return "not_applicable", {"reason": "Resource is not a device"}

    state = resource.state_json or {}
    disk_enc = state.get("disk_encrypted", False)

    if disk_enc:
        return "pass", {
            "message": f"Device '{resource.name}' ({state.get('os')}) has disk encryption enabled.",
        }
    return "fail", {
        "message": f"Device '{resource.name}' has disk encryption DISABLED.",
        "remediation": "Enable BitLocker or FileVault via MDM profile.",
    }


def check_laptop_screen_lock(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """
    T-DEV-SCREENLOCK (PDPB s.9(2)(b)):
    Ensures workstations lock screen automatically after inactivity.
    """
    if resource.type != "device":
        return "not_applicable", {"reason": "Resource is not a device"}

    state = resource.state_json or {}
    screen_lock = state.get("screen_lock", False)

    if screen_lock:
        return "pass", {
            "message": f"Device '{resource.name}' enforces screen lock timeout.",
        }
    return "fail", {
        "message": f"Device '{resource.name}' does NOT enforce automatic screen lock.",
        "remediation": "Configure screen timeout lock policy (maximum 5 minutes) via MDM.",
    }


# Resource types that can hold personal data (BUILD_SPEC Section 18: T-XB-01
# previously checked only databases and storage).
DATA_HOLDING_TYPES = ("database", "storage", "vm", "vendor_app")


def check_critical_data_residency(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """
    T-XB-01 (PDPB s.31(2)):
    Critical personal data shall only be processed in servers/infrastructure located in Pakistan.
    """
    # Every resource kind that can hold personal data, not only databases.
    if resource.type not in DATA_HOLDING_TYPES:
        return "not_applicable", {"reason": "Residency applies only to resources that store data"}

    state = resource.state_json or {}
    holds_critical = state.get("holds_critical", False)

    if not holds_critical and not tenant.handles_critical:
        return "not_applicable", {"reason": "Tenant and resource do not hold critical data"}

    region = (resource.region or "").lower()
    if not region:
        return "needs_evidence", {"message": "Resource region is unknown."}

    provider = state.get("provider")
    if provider:  # live connector: look the region up in seed/region_country_map.yaml
        from apps.inventory.models import ProviderRegion

        country = (ProviderRegion.objects.filter(provider=provider, region=region)
                   .values_list("country", flat=True).first())
        if not country:
            return "needs_evidence", {"message": f"Region '{region}' is not in the region map; attest its country."}
        in_pakistan = country == "PK"
    else:
        in_pakistan = region in ("pk", "pakistan", "ap-south-pk")
    if in_pakistan:
        return "pass", {
            "message": f"Critical data store '{resource.name}' is hosted inside Pakistan ({region}).",
        }
    return "fail", {
        "message": f"Critical data store '{resource.name}' is located in '{region}' outside Pakistan.",
        "remediation": "Migrate store to local Pakistan cloud region or on-premises facility under s.31(2).",
    }


def check_database_public(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """T-CLD-RDS-PUBLIC (PDPB s.9(2)(a)): the database is not reachable from the internet."""
    if resource.type != "database":
        return "not_applicable", {"reason": "Resource is not a database"}
    public = (resource.state_json or {}).get("publicly_accessible")
    if public is None:
        return "needs_evidence", {"message": f"Could not read whether '{resource.name}' is public."}
    if public:
        return "fail", {
            "message": f"Database '{resource.name}' is publicly accessible.",
            "remediation": "Turn off public accessibility and restrict the security group.",
        }
    return "pass", {"message": f"Database '{resource.name}' is not publicly accessible."}


def _active_admin(resource: Resource) -> bool:
    state = resource.state_json or {}
    return state.get("is_admin") is True and state.get("status", "active") == "active"


def check_admin_mfa(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """T-IDP-ADMIN-MFA (PDPB s.9(2)(c)): every active administrator has MFA."""
    if resource.type != "user_account" or not _active_admin(resource):
        return "not_applicable", {"reason": "Not an active administrator account"}
    mfa = (resource.state_json or {}).get("mfa_enabled")
    if mfa is None:
        return "needs_evidence", {"message": f"MFA registration of admin '{resource.owner_user_id}' is unknown."}
    if mfa:
        return "pass", {"message": f"Administrator '{resource.owner_user_id}' has MFA."}
    return "fail", {
        "message": f"Administrator '{resource.owner_user_id}' does NOT have MFA.",
        "remediation": "Turn on MFA for every administrator account first.",
    }


def check_admin_count(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """
    T-IDP-ADMIN-COUNT (PDPB s.9(2)(c)): the identity provider has no more
    active administrators than the configured maximum. Reported on each admin.
    """
    from django.conf import settings

    if resource.type != "user_account" or not _active_admin(resource):
        return "not_applicable", {"reason": "Not an active administrator account"}
    accounts = Resource.objects.for_tenant(tenant).filter(type="user_account")
    limit = settings.IDP_MAX_ADMINS
    if resource.integration_id:
        accounts = accounts.filter(integration_id=resource.integration_id)
        limit = int((resource.integration.config_json or {}).get("max_admins") or limit)
    count = sum(1 for r in accounts.only("state_json") if _active_admin(r))
    detail = {"admin_count": count, "max_admins": limit}
    if count <= limit:
        return "pass", {**detail, "message": f"{count} administrators (limit {limit})."}
    return "fail", {
        **detail,
        "message": f"{count} administrators exceed the limit of {limit}.",
        "remediation": "Remove administrator rights from accounts that do not need them.",
    }
