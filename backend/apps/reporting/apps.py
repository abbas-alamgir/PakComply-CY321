"""Layer 9: dashboard aggregates and the PDF report."""
from django.apps import AppConfig


class ReportingConfig(AppConfig):
    name = 'apps.reporting'
    label = 'reporting'
    verbose_name = 'Reporting'
