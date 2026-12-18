"""Celery application (BUILD_SPEC 4.2). Run: celery -A config worker -B"""
import os

from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.dev')

app = Celery('pakcomply')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
