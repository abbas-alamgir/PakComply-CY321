"""Device agent: enrolment codes, per-device tokens and the report endpoint (BUILD_SPEC 8.9)."""
from django.apps import AppConfig


class AgentConfig(AppConfig):
    name = 'apps.agent'
    label = 'agent'
    verbose_name = 'Device agent'
