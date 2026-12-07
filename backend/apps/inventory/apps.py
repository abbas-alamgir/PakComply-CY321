"""Layers 2-3: canonical resource store, snapshots and asset tables."""
from django.apps import AppConfig


class InventoryConfig(AppConfig):
    name = 'apps.inventory'
    label = 'inventory'
    verbose_name = 'Inventory'
