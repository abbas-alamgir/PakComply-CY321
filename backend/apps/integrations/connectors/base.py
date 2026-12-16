import abc
from typing import Any


class CredentialMissing(Exception):
    """The integration has no stored credential."""


class BaseConnector(abc.ABC):
    """
    Layer 1: Connector Base Class.
    All connectors strictly follow the Principle of Metadata Only:
    - Never reads customer personal data values, database rows, passwords, or email bodies.
    - Reads only configuration flags, encryption states, access policies, regions, and timestamps.
    - The read-only credential is stored Fernet-encrypted on the Integration and
      decrypted only when a connector runs. It is never logged.
    """

    def __init__(self, integration):
        self.integration = integration
        self.tenant = integration.tenant
        self.scopes = list(integration.scopes or [])

    def get_credential(self) -> str:
        """Decrypt the integration's credential. Raises CredentialMissing if none is stored."""
        secret = self.integration.get_credential()
        if not secret:
            raise CredentialMissing(f'No credential is stored for the {self.integration.type} integration.')
        return secret

    @abc.abstractmethod
    def collect(self) -> list[dict[str, Any]]:
        """
        Pulls metadata from the target provider.
        Returns a list of raw asset dictionaries.
        """
        raise NotImplementedError
