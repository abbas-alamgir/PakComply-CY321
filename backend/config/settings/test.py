"""
Test settings: fast password hashing, fixed encryption key, no throttling
surprises, emails kept in memory. Uses DATABASE_URL when set (CI runs the
suite on PostgreSQL too), otherwise an in-memory SQLite database.
"""
from .base import *  # noqa: F401,F403
from .base import derived_fernet_key, env

DEBUG = False

ALLOWED_HOSTS = ['testserver', 'localhost']

if not env('DATABASE_URL'):
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}

PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']  # speed only; never in production

FERNET_KEYS = [derived_fernet_key('pakcomply-test-only')]

MAILERS = {'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}

CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

LOGGING['root']['level'] = 'CRITICAL'  # noqa: F405

# Generous limits so ordinary tests never hit them; throttling has its own tests.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    'DEFAULT_THROTTLE_RATES': {'anon': '10000/minute', 'user': '10000/minute', 'auth': '10000/minute',
                               'agent_report': '10000/minute', 'scan': '10000/minute',
                               'connector_run': '10000/minute',
                               'trust_public': '10000/minute', 'tenant_export': '10000/minute'},
}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_BROKER_URL = 'memory://'
