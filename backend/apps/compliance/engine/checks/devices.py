"""
Device tests (BUILD_SPEC 8.9), PDPB s.9(2)(b) equipment security.

They read a device Resource's ``state_json``. Agent reports store each check
under ``state_json['checks']``; a check the agent could not read is
``{"status": "unknown", "error": ...}`` and gives ``needs_evidence``, never
``fail``. Older sample devices (from the Phase 1 demo connector) carry plain
booleans, which are still understood.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

Result = tuple[str, dict[str, Any]]
MAX_LOCK_SECONDS = 900
AV_SIGNATURE_DAYS = 7
STALE_DAYS = 7


def _is_device(resource) -> bool:
    return resource.type == 'device'


def _check(resource, key: str) -> dict | None:
    """The agent's result for ``key``, or None for a legacy sample device."""
    checks = (resource.state_json or {}).get('checks')
    if checks is None:
        return None
    value = checks.get(key)
    return value if isinstance(value, dict) else {'status': 'unknown', 'error': 'not reported'}


def _unknown(resource, what: str, check: dict) -> Result:
    return 'needs_evidence', {
        'message': f"The agent could not read {what} on '{resource.name}'.",
        'error': str(check.get('error', ''))[:300],
    }


def _when(value) -> datetime | None:
    if not value:
        return None
    value = re.sub(r'(\.\d{6})\d+', r'\1', str(value))  # Windows sends 7 fractional digits
    parsed = parse_datetime(value)
    if parsed is None:
        day = parse_date(value[:10])
        if day is None:
            return None
        parsed = datetime(day.year, day.month, day.day)
    return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed, timezone.get_default_timezone())


def check_disk_encryption(tenant, resource) -> Result:
    """T-DEV-DISK-ENC: BitLocker, Device Encryption, FileVault or LUKS is on."""
    if not _is_device(resource):
        return 'not_applicable', {'reason': 'Resource is not a device'}
    check = _check(resource, 'disk_encryption')
    if check is None:
        on = bool((resource.state_json or {}).get('disk_encrypted'))
    else:
        status = check.get('status')
        if status == 'unsupported':
            return 'needs_evidence', {
                'message': f"'{resource.name}' has neither BitLocker nor Device Encryption (Windows Home). "
                           'Upload evidence of another encryption method, or upgrade the edition.',
            }
        if status not in ('on', 'off'):
            return _unknown(resource, 'the disk encryption status', check)
        on = status == 'on'
    if on:
        return 'pass', {'message': f"Disk encryption is on for '{resource.name}'."}
    return 'fail', {'message': f"Disk encryption is off for '{resource.name}'.",
                    'remediation': 'Turn on BitLocker (Windows), FileVault (macOS) or LUKS (Linux).'}


def check_firewall(tenant, resource) -> Result:
    """T-DEV-FIREWALL: every firewall profile is enabled."""
    if not _is_device(resource):
        return 'not_applicable', {'reason': 'Resource is not a device'}
    check = _check(resource, 'firewall')
    if check is None:
        enabled = (resource.state_json or {}).get('firewall_enabled')
        if enabled is None:
            return 'needs_evidence', {'message': 'No firewall data for this device.'}
        off = [] if enabled else ['all']
    else:
        profiles = check.get('profiles')
        if not isinstance(profiles, list) or not profiles:
            return _unknown(resource, 'the firewall status', check)
        off = [str(p.get('name', '?')) for p in profiles if not p.get('enabled')]
    if not off:
        return 'pass', {'message': f"The firewall is on for every profile on '{resource.name}'."}
    return 'fail', {'message': f"The firewall is off on '{resource.name}' for: {', '.join(off)}.",
                    'profiles_off': off}


def check_antivirus(tenant, resource) -> Result:
    """T-DEV-AV: antivirus and real-time protection are on; signatures under 7 days old."""
    if not _is_device(resource):
        return 'not_applicable', {'reason': 'Resource is not a device'}
    check = _check(resource, 'antivirus')
    if check is None or check.get('status') == 'unknown' or 'antivirus_enabled' not in check:
        return _unknown(resource, 'the antivirus status', check or {})
    problems = []
    if not check.get('antivirus_enabled'):
        problems.append('antivirus is off')
    if not check.get('realtime_enabled'):
        problems.append('real-time protection is off')
    updated = _when(check.get('signature_updated'))
    if updated is None or timezone.now() - updated > timedelta(days=AV_SIGNATURE_DAYS):
        problems.append(f'signatures are older than {AV_SIGNATURE_DAYS} days')
    if problems:
        return 'fail', {'message': f"On '{resource.name}': {'; '.join(problems)}."}
    return 'pass', {'message': f"Antivirus is on and up to date on '{resource.name}'."}


def check_patch_age(tenant, resource) -> Result:
    """T-DEV-PATCH-30: the last update was installed within the configured number of days."""
    if not _is_device(resource):
        return 'not_applicable', {'reason': 'Resource is not a device'}
    check = _check(resource, 'last_patch_date')
    installed = _when(check.get('date')) if check else None
    if installed is None:
        return _unknown(resource, 'the update history', check or {})
    limit = int(getattr(settings, 'DEVICE_PATCH_MAX_DAYS', 30))
    age = (timezone.now() - installed).days
    if age <= limit:
        return 'pass', {'message': f"'{resource.name}' was updated {age} days ago.", 'age_days': age}
    return 'fail', {'message': f"'{resource.name}' was last updated {age} days ago (limit {limit}).",
                    'age_days': age}


def check_screen_lock(tenant, resource) -> Result:
    """T-DEV-SCREENLOCK: the screen locks after at most 900 seconds."""
    if not _is_device(resource):
        return 'not_applicable', {'reason': 'Resource is not a device'}
    check = _check(resource, 'screen_lock')
    if check is None:
        ok = bool((resource.state_json or {}).get('screen_lock'))
        detail = {}
    else:
        timeout = check.get('timeout_seconds')
        if timeout is None or check.get('status') == 'unknown':
            return _unknown(resource, 'the screen lock settings', check)
        ok = 0 < int(timeout) <= MAX_LOCK_SECONDS and check.get('secure') is not False
        detail = {'timeout_seconds': timeout, 'secure': check.get('secure')}
    if ok:
        return 'pass', {'message': f"'{resource.name}' locks within 15 minutes.", **detail}
    return 'fail', {'message': f"'{resource.name}' does not lock within 15 minutes, or unlocks without a password.",
                    **detail}


def check_stale(tenant, resource) -> Result:
    """T-DEV-STALE: the device reported in the last 7 days; otherwise needs_evidence."""
    if not _is_device(resource):
        return 'not_applicable', {'reason': 'Resource is not a device'}
    if resource.last_seen and timezone.now() - resource.last_seen <= timedelta(days=STALE_DAYS):
        return 'pass', {'message': f"'{resource.name}' reported on {resource.last_seen:%Y-%m-%d}."}
    return 'needs_evidence', {'message': f"'{resource.name}' has not reported for over {STALE_DAYS} days."}
