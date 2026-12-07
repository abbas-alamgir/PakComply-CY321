"""Tenants, users and the append-only audit log (Phase 0)."""
from django.apps import AppConfig


class TenancyConfig(AppConfig):
    name = 'apps.tenancy'
    label = 'tenancy'
    verbose_name = 'Tenancy'
