"""
Multi-tenancy query helpers shared by every tenant-owned model.

AGENTS.md rule: every tenant-owned record carries ``tenant_id`` and every
query filters by it. Tenant-scoped models expose ``objects = TenantManager()``
so callers write ``Model.objects.for_tenant(tenant)``.
"""
from django.db import models


class TenantQuerySet(models.QuerySet):
    """Ensures queries can be strictly isolated by tenant_id."""

    def for_tenant(self, tenant):
        if tenant is None:
            return self.none()
        tenant_id = tenant.id if hasattr(tenant, 'id') else tenant
        return self.filter(tenant_id=tenant_id)


class TenantManager(models.Manager):
    """Default manager for tenant-scoped models."""

    def get_queryset(self):
        return TenantQuerySet(self.model, using=self._db)

    def for_tenant(self, tenant):
        return self.get_queryset().for_tenant(tenant)
