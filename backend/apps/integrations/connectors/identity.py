from typing import Any, Dict, List
from .base import BaseConnector


class IdentityProviderConnector(BaseConnector):
    """
    Layer 1: Identity Provider Connector (Google Workspace / Microsoft Entra ID / Okta).
    Pulls employee account directory, MFA enforcement status, and admin role assignments.
    Satisfies PDPB s.9(2)(c) (personnel security and access integrity).
    """

    def collect(self) -> List[Dict[str, Any]]:
        # In production, uses Google Admin SDK Directory API / Microsoft Graph API.
        domain = f"{self.tenant.name.lower().replace(' ', '')}.pk"

        return [
            {
                "raw_type": "directory_user",
                "id": f"usr-001@{domain}",
                "name": "Tariq Mehmood",
                "email": f"tariq.mehmood@{domain}",
                "mfa_enabled": True,
                "is_admin": True,
                "status": "active",
                "days_since_last_login": 2,
                "groups": ["Security", "Management"],
            },
            {
                "raw_type": "directory_user",
                "id": f"usr-002@{domain}",
                "name": "Fatima Noor",
                "email": f"fatima.noor@{domain}",
                "mfa_enabled": True,
                "is_admin": False,
                "status": "active",
                "days_since_last_login": 1,
                "groups": ["Engineering"],
            },
            {
                "raw_type": "directory_user",
                "id": f"usr-003@{domain}",
                "name": "Bilal Ahmed",
                "email": f"bilal.ahmed@{domain}",
                "mfa_enabled": False,  # intentional defect: non-MFA user account
                "is_admin": False,
                "status": "active",
                "days_since_last_login": 5,
                "groups": ["Operations"],
            },
            {
                "raw_type": "directory_user",
                "id": f"usr-004@{domain}",
                "name": "Dormant Contractor",
                "email": f"contractor.dormant@{domain}",
                "mfa_enabled": False,
                "is_admin": False,
                "status": "active",
                "days_since_last_login": 120,  # intentional defect: inactive > 90 days without deprovisioning
                "groups": ["Vendors"],
            },
        ]
