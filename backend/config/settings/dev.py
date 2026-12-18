"""
Local development settings: DEBUG on, SQLite (or DATABASE_URL), Vite dev
server allowed by CORS, emails printed to the console.
"""
from .base import *  # noqa: F401,F403
from .base import SECRET_KEY, derived_fernet_key, env_list

DEBUG = True

ALLOWED_HOSTS = ['localhost', '127.0.0.1', '[::1]']

CORS_ALLOWED_ORIGINS = [
    'http://localhost:5173',
    'http://127.0.0.1:5173',
]
CSRF_TRUSTED_ORIGINS = CORS_ALLOWED_ORIGINS

# Development only: derive an encryption key from SECRET_KEY when FERNET_KEYS
# is not set. Production refuses to start without FERNET_KEYS.
FERNET_KEYS = env_list('FERNET_KEYS') or [derived_fernet_key(SECRET_KEY)]

# Readable logs in the terminal.
LOGGING['formatters']['json'] = {  # noqa: F405
    'format': '%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s',
}

# No Redis needed locally: connector runs execute inline unless a broker is configured.
CELERY_TASK_ALWAYS_EAGER = env('CELERY_TASK_ALWAYS_EAGER', '1') != '0'  # noqa: F405
