# Production image for the Django API and the Celery worker.
FROM python:3.14-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=config.settings.prod
WORKDIR /app
COPY requirements/ requirements/
RUN pip install -r requirements/prod.txt
COPY . .
# collectstatic needs settings to load; these throwaway values are never used at runtime.
RUN DJANGO_SECRET_KEY=build DJANGO_ALLOWED_HOSTS=x CORS_ALLOWED_ORIGINS=https://x \
    DATABASE_URL=postgres://x:x@x/x REDIS_URL=redis://x FERNET_KEYS=$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())') \
    python manage.py collectstatic --noinput
RUN useradd --system --uid 10001 pakcomply && mkdir -p /app/media && chown -R pakcomply /app/media
USER pakcomply
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "60", \
     "--access-logfile", "-"]
