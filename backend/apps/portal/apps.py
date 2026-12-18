"""Portals (BUILD_SPEC 6.10, Phase 8): auditor grants, the public trust page, tenant export and deletion."""
from django.apps import AppConfig


class PortalConfig(AppConfig):
    name = 'apps.portal'
    label = 'portal'
    verbose_name = 'Portals'
