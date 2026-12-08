"""Layer 1: read-only connector configuration and collectors."""
from django.apps import AppConfig


class IntegrationsConfig(AppConfig):
    name = 'apps.integrations'
    label = 'integrations'
    verbose_name = 'Integrations'
