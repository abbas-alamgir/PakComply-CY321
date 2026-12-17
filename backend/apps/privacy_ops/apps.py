"""Layer 6/8: privacy operations (breaches, data subject requests) and deadline clocks."""
from django.apps import AppConfig


class PrivacyOpsConfig(AppConfig):
    name = 'apps.privacy_ops'
    label = 'privacy_ops'
    verbose_name = 'Privacy operations'
