"""
Logging filters (BUILD_SPEC Section 13.6).

* ``RequestContextFilter`` adds request_id, user_id and tenant_id to every record.
* ``RedactSecretsFilter`` blanks out values whose key looks secret, in the
  record's extra fields and in dict arguments, so passwords, tokens and
  credentials never reach the logs.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from .context import request_context

SECRET_KEY_RE = re.compile(
    r'(pass(word)?|secret|token|credential|api[_-]?key|authorization|cookie|session|otp|mfa_code|recovery)',
    re.IGNORECASE,
)
REDACTED = '[redacted]'

_STANDARD_ATTRS = frozenset(vars(logging.makeLogRecord({})).keys()) | {'message', 'asctime'}


def redact(value: Any, depth: int = 0) -> Any:
    if depth > 5:
        return value
    if isinstance(value, dict):
        return {
            key: (REDACTED if isinstance(key, str) and SECRET_KEY_RE.search(key) else redact(item, depth + 1))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return type(value)(redact(item, depth + 1) for item in value)
    return value


class RequestContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        ctx = request_context.get() or {}
        request = getattr(record, 'request', None)  # django.request logs after middleware has finished
        record.request_id = ctx.get('request_id') or getattr(request, 'request_id', '-')
        record.user_id = ctx.get('user_id', '-')
        record.tenant_id = ctx.get('tenant_id', '-')
        return True


class RedactSecretsFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        for key in list(vars(record)):
            if key in _STANDARD_ATTRS:
                continue
            if SECRET_KEY_RE.search(key):
                setattr(record, key, REDACTED)
            else:
                setattr(record, key, redact(getattr(record, key)))
        if isinstance(record.args, dict):
            record.args = redact(record.args)
        elif isinstance(record.args, tuple):
            record.args = tuple(redact(arg) for arg in record.args)
        return True
