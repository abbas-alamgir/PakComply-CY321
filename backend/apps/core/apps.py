"""Shared tenancy helpers, security plumbing and platform health endpoints."""
from django.apps import AppConfig
from django.core import checks
from django.db.models.signals import post_migrate, pre_migrate


class CoreConfig(AppConfig):
    name = 'apps.core'
    label = 'core'
    verbose_name = 'Core'

    def ready(self):
        from . import rls, schema  # noqa: F401 - schema registers OpenAPI extensions

        # Migrations run as maintenance code; afterwards, row-level security
        # policies and append-only triggers are (re)applied on PostgreSQL.
        pre_migrate.connect(rls.on_pre_migrate, sender=self, dispatch_uid='core_rls_pre_migrate')
        post_migrate.connect(rls.on_post_migrate, sender=self, dispatch_uid='core_rls_post_migrate')
        checks.register(rls.check_database_role, checks.Tags.security, deploy=True)
