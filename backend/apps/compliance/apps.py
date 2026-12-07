"""Layers 4-5: frameworks, requirements, controls, tests and tasks."""
from django.apps import AppConfig


class ComplianceConfig(AppConfig):
    name = 'apps.compliance'
    label = 'compliance'
    verbose_name = 'Compliance'
