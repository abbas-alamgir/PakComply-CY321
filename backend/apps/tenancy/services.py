"""
Authentication services (BUILD_SPEC Section 13.1): login lockout, TOTP MFA
and recovery codes, password reset and invite emails.
"""
from __future__ import annotations

import hashlib
import secrets
import time

import pyotp
import segno
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.core.crypto import decrypt_str, encrypt_str

RECOVERY_CODE_COUNT = 10


# --- Login lockout -----------------------------------------------------------
# Counted per email address in the cache, whether or not the account exists,
# so the lockout behaves the same for real and unknown addresses.

def _lock_key(email: str) -> str:
    digest = hashlib.sha256(email.strip().lower().encode('utf-8')).hexdigest()
    return f'login-fail:{digest}'


def is_locked(email: str) -> bool:
    data = cache.get(_lock_key(email)) or {}
    return data.get('locked_until', 0) > time.time()


def register_failure(email: str) -> bool:
    """Count a failed login. Returns True if this failure locked the address."""
    key = _lock_key(email)
    data = cache.get(key) or {'count': 0, 'locked_until': 0}
    data['count'] += 1
    locked_now = False
    if data['count'] >= settings.LOGIN_MAX_FAILURES:
        data['locked_until'] = time.time() + settings.LOGIN_LOCKOUT_SECONDS
        data['count'] = 0
        locked_now = True
    cache.set(key, data, settings.LOGIN_LOCKOUT_SECONDS)
    return locked_now


def clear_failures(email: str) -> None:
    cache.delete(_lock_key(email))


# --- MFA ---------------------------------------------------------------------

def new_mfa_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(user, secret: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=settings.MFA_ISSUER)


def qr_svg_data_uri(uri: str) -> str:
    """The provisioning URI as a QR code, rendered locally (no third-party service)."""
    return segno.make(uri, error='m').svg_data_uri(scale=5, dark='#25232A', light='#FFFFFF')


def store_secret(user, secret: str) -> None:
    user.mfa_secret_enc = encrypt_str(secret)


def verify_totp(user, code: str) -> bool:
    if not user.mfa_secret_enc or not code:
        return False
    code = ''.join(ch for ch in str(code) if ch.isdigit())
    if len(code) != 6:
        return False
    secret = decrypt_str(user.mfa_secret_enc)
    totp = pyotp.TOTP(secret)
    # Reject a code that was already used in this time window (replay).
    window = int(time.time()) // 30
    replay_key = f'mfa-used:{user.pk}:{code}'
    if not totp.verify(code, valid_window=1):
        return False
    if not cache.add(replay_key, window, 90):
        return False
    return True


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().lower().replace('-', '').encode('utf-8')).hexdigest()


def issue_recovery_codes(user) -> list[str]:
    """Create 10 new one-time codes, store their hashes, return the codes once."""
    codes = [f'{secrets.token_hex(4)}-{secrets.token_hex(4)}' for _ in range(RECOVERY_CODE_COUNT)]
    user.mfa_recovery_codes = [_hash_code(code) for code in codes]
    return codes


def use_recovery_code(user, code: str) -> bool:
    """Consume a recovery code. Each code works once."""
    if not code:
        return False
    hashed = _hash_code(code)
    remaining = list(user.mfa_recovery_codes or [])
    for index, stored in enumerate(remaining):
        if secrets.compare_digest(stored, hashed):
            del remaining[index]
            user.mfa_recovery_codes = remaining
            user.save(update_fields=['mfa_recovery_codes'])
            return True
    return False


# --- Emails ------------------------------------------------------------------

def send_password_reset(user) -> None:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    link = f'{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}'
    send_mail(
        subject='Reset your PakComply password',
        message=(
            'Someone asked to reset the password for your PakComply account.\n\n'
            f'Open this link within 1 hour to choose a new password:\n{link}\n\n'
            'If you did not ask for this, ignore this email. Your password stays the same.'
        ),
        from_email=None,
        recipient_list=[user.email],
    )


def send_invite(invite, token: str) -> None:
    link = f'{settings.FRONTEND_URL}/accept-invite?token={token}'
    inviter = invite.invited_by.name or invite.invited_by.email if invite.invited_by else 'An administrator'
    send_mail(
        subject=f'You have been invited to {invite.tenant.name} on PakComply',
        message=(
            f'{inviter} invited you to join {invite.tenant.name} on PakComply as {invite.get_role_display()}.\n\n'
            f'Open this link within 7 days to set up your account:\n{link}\n'
        ),
        from_email=None,
        recipient_list=[invite.email],
    )
