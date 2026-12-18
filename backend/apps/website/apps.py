"""Website scanner (BUILD_SPEC 8.6)."""
from django.apps import AppConfig


class WebsiteConfig(AppConfig):
    name = 'apps.website'
    label = 'website'
    verbose_name = 'Website scanner'
