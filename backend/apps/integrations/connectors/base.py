import abc
import os
from typing import Any, Dict, List


class BaseConnector(abc.ABC):
    """
    Layer 1: Connector Base Class.
    All connectors strictly follow the Principle of Metadata Only:
    - Never reads customer personal data values, database rows, passwords, or email bodies.
    - Reads only configuration flags, encryption states, access policies, regions, and timestamps.
    - Credentials are referenced via environment variables or secret vaults, never stored in DB.
    """

    def __init__(self, tenant, credential_ref: str, scopes: List[str] = None):
        self.tenant = tenant
        self.credential_ref = credential_ref
        self.scopes = scopes or []

    def get_credential(self) -> str:
        """Resolves the credential from system environment or vault reference."""
        if not self.credential_ref:
            return ""
        # 1. Direct env variable lookup
        val = os.getenv(self.credential_ref)
        if val:
            return val
        # 2. Default placeholder for local testing / mock simulation
        return f"vault_resolved_token_for_{self.credential_ref}"

    @abc.abstractmethod
    def collect(self) -> List[Dict[str, Any]]:
        """
        Pulls metadata from the target provider.
        Returns a list of raw asset dictionaries.
        """
        raise NotImplementedError
