"""
Field encryption for secrets PakComply must store (BUILD_SPEC Section 13.3):
connector credentials and MFA secrets.

Keys come from ``settings.FERNET_KEYS`` (env ``FERNET_KEYS``, comma-separated).
The first key encrypts; every key can decrypt, so keys can be rotated:
add a new key at the front, run ``manage.py rotate_fernet_keys``, then remove
the old key.
"""
from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class DecryptionError(Exception):
    """Stored ciphertext could not be decrypted with any configured key."""


@lru_cache(maxsize=1)
def _fernet() -> MultiFernet:
    keys = list(getattr(settings, 'FERNET_KEYS', []) or [])
    if not keys:
        raise ImproperlyConfigured('FERNET_KEYS is not set.')
    try:
        return MultiFernet([Fernet(key.encode() if isinstance(key, str) else key) for key in keys])
    except (ValueError, TypeError) as exc:
        raise ImproperlyConfigured('FERNET_KEYS contains an invalid key.') from exc


def reset_key_cache() -> None:
    """Forget the cached keys (used by tests and after rotation)."""
    _fernet.cache_clear()


def encrypt_str(value: str) -> str:
    if value is None or value == '':
        return ''
    return _fernet().encrypt(value.encode('utf-8')).decode('ascii')


def decrypt_str(token: str) -> str:
    if not token:
        return ''
    try:
        return _fernet().decrypt(token.encode('ascii')).decode('utf-8')
    except InvalidToken as exc:
        raise DecryptionError('Stored secret could not be decrypted.') from exc


def rotate_str(token: str) -> str:
    """Re-encrypt ``token`` with the current primary key."""
    if not token:
        return ''
    try:
        return _fernet().rotate(token.encode('ascii')).decode('ascii')
    except InvalidToken as exc:
        raise DecryptionError('Stored secret could not be decrypted.') from exc
