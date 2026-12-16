"""
Production settings: DEBUG off, PostgreSQL, hosts and origins from the
environment, HTTPS-only cookies and HSTS. Refuses to start if a required
variable is missing. Requires the packages in requirements/prod.txt.
"""
import os

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import env_list


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ImproperlyConfigured(f'{name} must be set in production.')
    return value


def _require_list(name: str) -> list[str]:
    values = env_list(name)
    if not values:
        raise ImproperlyConfigured(f'{name} must be set in production.')
    return values


DEBUG = False

ALLOWED_HOSTS = _require_list('DJANGO_ALLOWED_HOSTS')
CORS_ALLOWED_ORIGINS = _require_list('CORS_ALLOWED_ORIGINS')
CSRF_TRUSTED_ORIGINS = env_list('CSRF_TRUSTED_ORIGINS') or CORS_ALLOWED_ORIGINS

DATABASES = {'default': dj_database_url.parse(_require_env('DATABASE_URL'), conn_max_age=60)}
if DATABASES['default']['ENGINE'] != 'django.db.backends.postgresql':
    raise ImproperlyConfigured('Production must use PostgreSQL (row-level security).')

FERNET_KEYS = _require_list('FERNET_KEYS')
_require_env('REDIS_URL')  # shared cache for throttling and login lockout

# HTTPS hardening
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
