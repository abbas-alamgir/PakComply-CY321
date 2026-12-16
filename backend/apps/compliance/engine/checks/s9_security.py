from typing import Any

from apps.inventory.models import Resource
from apps.tenancy.models import Tenant


def check_storage_encryption(tenant: Tenant, resource: Resource) -> tuple[str, dict[str, Any]]:
    """
    T-SEC-STORAGE-ENCRYPT (PDPB s.9(2)(a)):
    Verifies storage buckets (e.g. S3) have server-side encryption enabled at rest.
    """
    if resource.type != "storage":
        return "not_applicable", {"reason": "Resource is not a storage bucket"}

    state = resource.state_json or {}
    encrypted = state.get("encrypted", False)
    enc_type = state.get("encryption_type", "None")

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
    T-SEC-STORAGE-NO-PUBLIC (PDPB s.9(2)(a)):
    Verifies storage buckets strictly block public read and write access.
    """
    if resource.type != "storage":
        return "not_applicable", {"reason": "Resource is not a storage bucket"}

    state = resource.state_json or {}
    blocked = state.get("public_access_blocked", False)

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
    T-SEC-DB-ENCRYPT (PDPB s.9(2)(a)):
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
    T-ID-MFA-ENFORCED (PDPB s.9(2)(c)):
    Ensures employee identity accounts enforce Multi-Factor Authentication.
    """
    if resource.type != "user_account":
        return "not_applicable", {"reason": "Resource is not an identity user account"}

    state = resource.state_json or {}
    mfa = state.get("mfa_enabled", False)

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
    T-ID-OFFBOARDING (PDPB s.9(2)(c)):
    Verifies that inactive user accounts (> 90 days without login) are deactivated.
    """
    if resource.type != "user_account":
        return "not_applicable", {"reason": "Resource is not an identity user account"}

    state = resource.state_json or {}
    days_inactive = state.get("days_since_last_login", 0)
    status = state.get("status", "active")

    if status != "active":
        return "pass", {"message": f"Inactive account '{resource.owner_user_id}' is deactivated."}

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
    T-DEV-DISK-ENCRYPT (PDPB s.9(2)(b)):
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
    T-DEV-SCREEN-LOCK (PDPB s.9(2)(b)):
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

    in_pakistan = region in ("pk", "pakistan", "ap-south-pk")
    if in_pakistan:
        return "pass", {
            "message": f"Critical data store '{resource.name}' is hosted inside Pakistan ({region}).",
        }
    return "fail", {
        "message": f"Critical data store '{resource.name}' is located in '{region}' outside Pakistan.",
        "remediation": "Migrate store to local Pakistan cloud region or on-premises facility under s.31(2).",
    }
