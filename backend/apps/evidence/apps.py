"""Layer 7: write-once, SHA-256 fingerprinted evidence vault."""
from django.apps import AppConfig


class EvidenceConfig(AppConfig):
    name = 'apps.evidence'
    label = 'evidence'
    verbose_name = 'Evidence'
