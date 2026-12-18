"""
Google Workspace (BUILD_SPEC 8.7): Admin SDK Directory API ``users.list`` with
the read-only scope ``admin.directory.user.readonly``, through a service
account with domain-wide delegation.

Credential (JSON, stored encrypted): the service account key file Google
issues (``client_email``, ``private_key``). ``config_json.admin_email`` names
the super admin the service account acts as (the delegation subject).

Read: primaryEmail, isAdmin, isDelegatedAdmin, suspended, isEnrolledIn2Sv,
isEnforcedIn2Sv, lastLoginTime, creationTime. Nothing else.
"""
from __future__ import annotations

import base64
import json
import time
from typing import Any

from django.utils import timezone

from .base import BaseConnector, ConnectorError, HttpJsonMixin, credential_json, days_since

SCOPE = 'https://www.googleapis.com/auth/admin.directory.user.readonly'
# Fixed: a token_uri inside an uploaded key file is never followed.
TOKEN_URL = 'https://oauth2.googleapis.com/token'  # nosec B105 - a public endpoint, not a secret
USERS_URL = 'https://admin.googleapis.com/admin/directory/v1/users'
FIELDS = ('nextPageToken,users(id,primaryEmail,name/fullName,isAdmin,isDelegatedAdmin,suspended,'
          'isEnrolledIn2Sv,isEnforcedIn2Sv,lastLoginTime,creationTime)')
MAX_PAGES = 200


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def signed_assertion(client_email: str, private_key_pem: str, subject: str, now: int | None = None) -> str:
    """An RS256 JWT for the OAuth 2.0 JWT-bearer grant (RFC 7523)."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    now = int(now or time.time())
    header = {'alg': 'RS256', 'typ': 'JWT'}
    claims = {'iss': client_email, 'sub': subject, 'scope': SCOPE, 'aud': TOKEN_URL, 'iat': now, 'exp': now + 3600}
    signing_input = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(claims).encode())}"
    try:
        key = serialization.load_pem_private_key(private_key_pem.encode(), password=None)
    except (ValueError, TypeError):
        raise ConnectorError('The service account private key could not be read.') from None
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ConnectorError('The service account key must be an RSA key.')
    signature = key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f'{signing_input}.{_b64(signature)}'


class GoogleWorkspaceConnector(HttpJsonMixin, BaseConnector):
    provider_name = 'Google Workspace'

    def collect(self) -> list[dict[str, Any]]:
        cred = credential_json(self)
        subject = (self.integration.config_json or {}).get('admin_email', '')
        if not (cred.get('client_email') and cred.get('private_key') and subject):
            raise ConnectorError('Google Workspace needs a service account key and config.admin_email.')
        assertion = signed_assertion(cred['client_email'], cred['private_key'], subject)
        now = timezone.now()
        items: list[dict[str, Any]] = []
        with self._client() as client:
            token = self._send(client, 'POST', TOKEN_URL, data={
                'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': assertion,
            }).get('access_token')
            if not token:
                raise ConnectorError('Google did not issue an access token.')
            headers = {'Authorization': f'Bearer {token}'}
            params = {'customer': 'my_customer', 'maxResults': '500', 'projection': 'basic', 'fields': FIELDS}
            for _ in range(MAX_PAGES):
                page = self._send(client, 'GET', USERS_URL, params=params, headers=headers)
                items += [self._user(u, now) for u in page.get('users', [])]
                if not page.get('nextPageToken'):
                    break
                params['pageToken'] = page['nextPageToken']
        return items

    @staticmethod
    def _user(u: dict, now) -> dict[str, Any]:
        email = u.get('primaryEmail', '')
        return {
            'raw_type': 'directory_user',
            'provider': 'google_workspace',
            'id': f"google:{u.get('id') or email}",
            'name': (u.get('name') or {}).get('fullName') or email,
            'email': email,
            'mfa_enabled': bool(u.get('isEnrolledIn2Sv')),
            'mfa_enforced': bool(u.get('isEnforcedIn2Sv')),
            'is_admin': bool(u.get('isAdmin') or u.get('isDelegatedAdmin')),
            'status': 'suspended' if u.get('suspended') else 'active',
            'days_since_last_login': days_since(u.get('lastLoginTime'), now),
            'created_days_ago': days_since(u.get('creationTime'), now),
        }
