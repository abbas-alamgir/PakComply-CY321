"""In-app alerts, emailed to members who want that type (BUILD_SPEC 10.4)."""
from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction

from .models import ALERT_TYPES, Alert, AlertPreference

logger = logging.getLogger(__name__)
EMAIL_ROLES = ('admin', 'dpo', 'engineer')
ALL_TYPES = [t for t, _ in ALERT_TYPES]


def raise_alert(tenant_id, type_, key, *, title, message='', severity='warning', object_type='', object_id='') -> int:
    """Create the alert unless one with this key exists. Returns 1 if created, else 0."""
    try:
        with transaction.atomic():
            alert, created = Alert.objects.get_or_create(
                tenant_id=tenant_id, dedupe_key=key,
                defaults={'type': type_, 'title': title[:255], 'message': message, 'severity': severity,
                          'object_type': object_type, 'object_id': object_id})
    except IntegrityError:  # raised concurrently by another worker
        return 0
    if created:
        _email(alert)
    return int(created)


def wants_email(user, type_) -> bool:
    pref = AlertPreference.objects.filter(user=user).first()
    return pref is None or type_ in pref.email_types


def _email(alert) -> None:
    if not getattr(settings, 'ALERT_EMAILS_ENABLED', False):
        return
    from apps.tenancy.models import User
    recipients = [u.email for u in User.objects.filter(tenant_id=alert.tenant_id, role__in=EMAIL_ROLES,
                                                       status='active', is_active=True).exclude(email='')
                  if wants_email(u, alert.type)]
    if not recipients:
        return
    try:
        send_mail(f'[PakComply] {alert.title}', alert.message or alert.title, None, recipients)
    except Exception:  # email trouble must never block the clock run
        logger.exception('alert_email_failed')
