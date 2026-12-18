"""
Microsoft 365 / Entra ID (BUILD_SPEC 8.7) through Microsoft Graph v1.0 with
an app registration (client credentials). Application permissions, all
read-only: ``User.Read.All`` and ``AuditLog.Read.All`` (signInActivity and
the authentication-methods registration report; the report needs Entra ID P1).

Credential (JSON, stored encrypted): ``tenant_id``, ``client_id``,
``client_secret``.

Read: /users (accountEnabled, signInActivity, createdDateTime) and
/reports/authenticationMethods/userRegistrationDetails (isMfaRegistered,
isAdmin). Nothing else.
"""
from __future__ import annotations

import re
from typing import Any

from django.utils import timezone

from .base import BaseConnector, ConnectorError, HttpJsonMixin, credential_json, days_since

GRAPH = 'https://graph.microsoft.com/v1.0'
USERS_URL = (f'{GRAPH}/users?$select=id,displayName,userPrincipalName,accountEnabled,signInActivity,'
             'createdDateTime&$top=999')
MFA_URL = f'{GRAPH}/reports/authenticationMethods/userRegistrationDetails?$top=999'
TENANT_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9.-]{0,99}$')
MAX_PAGES = 200


class Microsoft365Connector(HttpJsonMixin, BaseConnector):
    provider_name = 'Microsoft 365'

    def _pages(self, client, url: str, headers: dict) -> list[dict]:
        rows: list[dict] = []
        for _ in range(MAX_PAGES):
            page = self._send(client, 'GET', url, headers=headers)
            rows += page.get('value', [])
            url = page.get('@odata.nextLink') or ''
            if not url:
                break
            if not url.startswith(GRAPH + '/'):  # only ever follow Graph's own links
                raise ConnectorError('Microsoft Graph returned an unexpected next-page link.')
        return rows

    def collect(self) -> list[dict[str, Any]]:
        cred = credential_json(self)
        tenant_id, client_id, secret = cred.get('tenant_id', ''), cred.get('client_id', ''), cred.get('client_secret')
        if not (TENANT_RE.match(tenant_id) and client_id and secret):
            raise ConnectorError('Microsoft 365 needs tenant_id, client_id and client_secret.')
        now = timezone.now()
        with self._client() as client:
            token = self._send(client, 'POST', f'https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token',
                               data={'grant_type': 'client_credentials', 'client_id': client_id,
                                     'client_secret': secret,
                                     'scope': 'https://graph.microsoft.com/.default'}).get('access_token')
            if not token:
                raise ConnectorError('Microsoft did not issue an access token.')
            headers = {'Authorization': f'Bearer {token}'}
            users = self._pages(client, USERS_URL, headers)
            registration = {r.get('id'): r for r in self._pages(client, MFA_URL, headers)}
        return [self._user(u, registration.get(u.get('id')), now) for u in users]

    @staticmethod
    def _user(u: dict, reg: dict | None, now) -> dict[str, Any]:
        email = u.get('userPrincipalName', '')
        activity = u.get('signInActivity') or {}
        signins = [activity.get(k) for k in ('lastSuccessfulSignInDateTime', 'lastSignInDateTime',
                                             'lastNonInteractiveSignInDateTime') if activity.get(k)]
        return {
            'raw_type': 'directory_user',
            'provider': 'microsoft365',
            'id': f"m365:{u.get('id') or email}",
            'name': u.get('displayName') or email,
            'email': email,
            # No registration row means the report did not cover the user: unknown, not "no MFA".
            'mfa_enabled': None if reg is None else bool(reg.get('isMfaRegistered')),
            'is_admin': bool(reg and reg.get('isAdmin')),
            'status': 'active' if u.get('accountEnabled', True) else 'suspended',
            'days_since_last_login': min((d for d in (days_since(s, now) for s in signins) if d is not None),
                                         default=None),
            'created_days_ago': days_since(u.get('createdDateTime'), now),
        }
