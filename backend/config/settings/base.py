"""
Base settings shared by every environment.

Environment-specific modules (dev.py, test.py, prod.py) import from here and
override. Select one with DJANGO_SETTINGS_MODULE, e.g. ``config.settings.dev``.
Every secret comes from the environment or ``backend/.env``, never from code.
"""

import base64
import hashlib
import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# backend/ (config/settings/base.py -> parents[2])
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Load secrets from backend/.env (git-ignored). Real environment variables win.
load_dotenv(BASE_DIR / '.env')


def env(name: str, default: str = '') -> str:
    return os.environ.get(name, default)


def env_list(name: str, default: str = '') -> list[str]:
    return [item.strip() for item in env(name, default).split(',') if item.strip()]


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


SECRET_KEY = env('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    raise ImproperlyConfigured(
        'DJANGO_SECRET_KEY is not set. Copy backend/.env.example to backend/.env and set it.'
    )

DEBUG = False

ALLOWED_HOSTS: list[str] = []

# Application definition
DJANGO_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

THIRD_PARTY_APPS = [
    'rest_framework',
    'corsheaders',
    'drf_spectacular',
    'drf_spectacular_sidecar',
]

LOCAL_APPS = [
    'apps.core',
    'apps.tenancy',
    'apps.integrations',
    'apps.inventory',
    'apps.compliance',
    'apps.evidence',
    'apps.privacy_ops',
    'apps.reporting',
    'apps.agent',
    'apps.website',
    'apps.portal',
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    'apps.core.middleware.RequestIDMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.csp.ContentSecurityPolicyMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'apps.core.middleware.SessionTimeoutMiddleware',
    'apps.core.middleware.TenantRLSMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

# Database: DATABASE_URL (e.g. postgres://user:pass@host:5432/pakcomply),
# otherwise the local SQLite file.
DATABASES = {
    'default': dj_database_url.config(
        default=f"sqlite:///{(BASE_DIR / 'db.sqlite3').as_posix()}",
        conn_max_age=60,
    )
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Cache: Redis when REDIS_URL is set (shared by all processes, needed for
# throttling and login lockout in production); otherwise in-process memory.
REDIS_URL = env('REDIS_URL')
if REDIS_URL:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.redis.RedisCache', 'LOCATION': REDIS_URL}}
else:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

# Custom User Model
AUTH_USER_MODEL = 'tenancy.User'

# Passwords: Argon2 first; older hashes are upgraded on next login.
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.Argon2PasswordHasher',
    'django.contrib.auth.hashers.PBKDF2PasswordHasher',
]

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 12}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Password reset links are single-use and expire after 1 hour.
PASSWORD_RESET_TIMEOUT = 60 * 60

# Sessions (BUILD_SPEC Section 13.1): 30 minutes idle, 12 hours in total.
SESSION_COOKIE_AGE = 12 * 60 * 60
SESSION_IDLE_TIMEOUT = 30 * 60
SESSION_ABSOLUTE_TIMEOUT = 12 * 60 * 60
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_NAME = 'pakcomply_session'
# The frontend reads the CSRF cookie to send the X-CSRFToken header.
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = 'Lax'

# Login lockout: 5 failed attempts lock the email address for 15 minutes.
LOGIN_MAX_FAILURES = 5
LOGIN_LOCKOUT_SECONDS = 15 * 60

# MFA
MFA_ISSUER = 'PakComply'
MFA_PENDING_SECONDS = 5 * 60

# Field encryption keys (apps.core.crypto). Comma-separated Fernet keys; the
# first encrypts, all decrypt. Generate one with:
#   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
FERNET_KEYS = env_list('FERNET_KEYS')


def derived_fernet_key(secret: str) -> str:
    """A development-only key derived from SECRET_KEY. Production must set FERNET_KEYS."""
    digest = hashlib.sha256(f'pakcomply-dev-fernet:{secret}'.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode()


# Where links in emails (password reset, invites) point.
FRONTEND_URL = env('FRONTEND_URL', 'http://localhost:5173')

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Karachi'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Media files (Evidence storage)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Email (Django 6.1 MAILERS): console in development; SMTP when EMAIL_HOST is set.
if env('EMAIL_HOST'):
    MAILERS = {
        'default': {
            'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
            'OPTIONS': {
                'host': env('EMAIL_HOST'),
                'port': int(env('EMAIL_PORT', '587')),
                'username': env('EMAIL_HOST_USER'),
                'password': env('EMAIL_HOST_PASSWORD'),
                'use_tls': env_bool('EMAIL_USE_TLS', True),
                'timeout': 15,
            },
        },
    }
else:
    MAILERS = {'default': {'BACKEND': 'django.core.mail.backends.console.EmailBackend'}}
DEFAULT_FROM_EMAIL = env('DEFAULT_FROM_EMAIL', 'PakComply <no-reply@pakcomply.local>')

# REST Framework settings
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'apps.core.api.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'apps.core.permissions.IsTenantMember',
        'apps.core.permissions.AuditorReadOnly',
    ],
    'DEFAULT_PAGINATION_CLASS': 'apps.core.api.DefaultCursorPagination',
    'PAGE_SIZE': 50,
    'EXCEPTION_HANDLER': 'apps.core.exceptions.api_exception_handler',
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
        'rest_framework.throttling.ScopedRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '120/minute',
        'user': '600/minute',
        'auth': '10/minute',
        'agent_report': '12/hour',
        'scan': '20/hour',
        'connector_run': '30/hour',
        'trust_public': '60/minute',
        'tenant_export': '5/hour',
    },
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'PakComply API',
    'DESCRIPTION': (
        'Readiness assessment against the draft Personal Data Protection Bill, 2023. '
        'Not legal advice. Not proof of legal compliance.'
    ),
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'SCHEMA_PATH_PREFIX': r'/api/v1',
    # Self-hosted Swagger UI assets: no third-party CDN (AGENTS.md 6.3).
    'SWAGGER_UI_DIST': 'SIDECAR',
    'SWAGGER_UI_FAVICON_HREF': 'SIDECAR',
    'REDOC_DIST': 'SIDECAR',
    # Tenant.role (controller/processor) and User.role (admin/dpo/...) share a field name.
    'ENUM_NAME_OVERRIDES': {
        'OrgRoleEnum': 'apps.tenancy.models.Tenant.ROLE_CHOICES',
        'UserRoleEnum': 'apps.tenancy.models.User.ROLE_CHOICES',
        'PolicySourceEnum': 'apps.inventory.models.PolicyDocument.SOURCE_CHOICES',
    },
}

# CORS: only the configured frontend origins, with cookies.
CORS_ALLOWED_ORIGINS: list[str] = []
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS: list[str] = []

# Security headers (BUILD_SPEC Section 13.3). Django 6 builds the CSP header.
from django.utils.csp import CSP  # noqa: E402

SECURE_CSP = {
    'default-src': [CSP.SELF],
    'script-src': [CSP.SELF],
    'style-src': [CSP.SELF],
    'img-src': [CSP.SELF, 'data:'],
    'font-src': [CSP.SELF],
    'connect-src': [CSP.SELF],
    'frame-ancestors': [CSP.NONE],
    'base-uri': [CSP.SELF],
    'form-action': [CSP.SELF],
    'object-src': [CSP.NONE],
}
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'

# Logging: JSON lines with request ID, user and tenant; secrets redacted.
LOG_LEVEL = env('LOG_LEVEL', 'INFO')
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'request_context': {'()': 'apps.core.logfilters.RequestContextFilter'},
        'redact_secrets': {'()': 'apps.core.logfilters.RedactSecretsFilter'},
    },
    'formatters': {
        'json': {
            '()': 'pythonjsonlogger.json.JsonFormatter',
            'fmt': '%(asctime)s %(levelname)s %(name)s %(message)s %(request_id)s %(user_id)s %(tenant_id)s',
            'rename_fields': {'asctime': 'time', 'levelname': 'level', 'name': 'logger'},
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'json',
            'filters': ['request_context', 'redact_secrets'],
        },
    },
    'root': {'handlers': ['console'], 'level': LOG_LEVEL},
    'loggers': {
        'django.db.backends': {'level': 'WARNING'},
    },
}

# Policy analyzer Mode A (BUILD_SPEC 8.5). Empty means keyword mode only.
# The API key is read from ANTHROPIC_API_KEY at call time, never stored here.
LLM_PROVIDER = env('LLM_PROVIDER', '')
LLM_MODEL = env('LLM_MODEL', '')

# Deadline clocks (BUILD_SPEC 11.1). Leave unset to use apps.privacy_ops.clocks.DEFAULT_CLOCKS.
PRIVACY_CLOCKS = None

# Alert emails go out only when SMTP is configured.
ALERT_EMAILS_ENABLED = bool(env('EMAIL_HOST'))

# Phase 6: device tests (BUILD_SPEC 8.9).
DEVICE_PATCH_MAX_DAYS = int(env('DEVICE_PATCH_MAX_DAYS', '30'))

# Phase 7: identity connectors (BUILD_SPEC 8.7). An organisation can override it
# per integration (config_json.max_admins).
IDP_MAX_ADMINS = int(env('IDP_MAX_ADMINS') or '4')

# Celery (BUILD_SPEC 4.2): connector runs every day, deadline clocks every 15 minutes.
# Without a broker (local development) tasks run inline: CELERY_TASK_ALWAYS_EAGER=1.
from celery.schedules import crontab  # noqa: E402

CELERY_BROKER_URL = env('CELERY_BROKER_URL') or REDIS_URL or 'redis://localhost:6379/0'
CELERY_TASK_ALWAYS_EAGER = env('CELERY_TASK_ALWAYS_EAGER', '0') == '1'
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TASK_IGNORE_RESULT = True
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
CELERY_BEAT_SCHEDULE = {
    'connectors-daily': {
        'task': 'apps.integrations.tasks.run_scheduled',
        'schedule': crontab(hour=2, minute=0),
    },
    'clocks-every-15-minutes': {
        'task': 'apps.integrations.tasks.check_clocks',
        'schedule': crontab(minute='*/15'),
    },
    'tenant-purge-daily': {
        'task': 'apps.portal.tasks.purge_tenants',
        'schedule': crontab(hour=3, minute=0),
    },
}

# Phase 8 portals. Auditors see nothing without an active, time-limited grant.
# Not read from the environment on purpose: it cannot be switched off in production.
AUDITOR_GRANTS_REQUIRED = True

# Optional AI rewording of recommendations (BUILD_SPEC 9.5). Also needs LLM_PROVIDER and the
# organisation setting "ai_rewording". The legal reference and fine amounts are always checked.
LLM_REWORD_TIMEOUT = 20
