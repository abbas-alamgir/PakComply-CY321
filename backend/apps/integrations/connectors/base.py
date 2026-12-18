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


class ConnectorError(Exception):
    """A run failed for a reason a retry will not fix (bad credential, missing permission)."""


class TransientConnectorError(ConnectorError):
    """A run failed for a reason a retry may fix (rate limit, provider outage, timeout)."""


def credential_json(connector: BaseConnector) -> dict[str, Any]:
    """The decrypted credential, which every live connector stores as a JSON object."""
    import json

    try:
        value = json.loads(connector.get_credential())
    except ValueError:
        raise ConnectorError('The stored credential is not valid JSON.') from None
    if not isinstance(value, dict):
        raise ConnectorError('The stored credential must be a JSON object.')
    return value


def days_since(value, now) -> int | None:
    """Whole days from an ISO 8601 timestamp to ``now``; None when missing or before 1971 (never)."""
    from datetime import datetime

    if not value:
        return None
    try:
        when = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    if when.year < 1971:  # Google reports 1970-01-01 for "never signed in"
        return None
    return max(0, (now - when).days)


class HttpJsonMixin:
    """GET/POST JSON with errors mapped to ConnectorError, never echoing request bodies."""

    timeout = 30.0

    def __init__(self, *args, transport=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._transport = transport  # tests pass an httpx.MockTransport

    def _client(self):
        import httpx

        return httpx.Client(timeout=self.timeout, transport=self._transport, follow_redirects=False)

    def _send(self, client, method: str, url: str, **kwargs) -> dict[str, Any]:
        import httpx

        try:
            resp = client.request(method, url, **kwargs)
        except httpx.TimeoutException:
            raise TransientConnectorError(f'Timed out calling {self.provider_name}.') from None
        except httpx.HTTPError:
            raise TransientConnectorError(f'Could not reach {self.provider_name}.') from None
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransientConnectorError(f'{self.provider_name} returned HTTP {resp.status_code}; will retry.')
        if resp.status_code in (401, 403):
            raise ConnectorError(f'{self.provider_name} refused the credential or a permission is missing '
                                 f'(HTTP {resp.status_code}).')
        if resp.status_code >= 400:
            raise ConnectorError(f'{self.provider_name} returned HTTP {resp.status_code}.')
        try:
            return resp.json()
        except ValueError:
            raise ConnectorError(f'{self.provider_name} returned a response that is not JSON.') from None
