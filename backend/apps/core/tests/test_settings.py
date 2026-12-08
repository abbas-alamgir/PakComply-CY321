import os
from pathlib import Path

from django.conf import settings
from django.test import TestCase


class SecretsConfigurationTests(TestCase):
    """AGENTS.md rule 2: SECRET_KEY must come from the environment, not source."""

    def test_secret_key_loaded_from_environment(self):
        self.assertTrue(settings.SECRET_KEY)
        self.assertEqual(settings.SECRET_KEY, os.environ.get('DJANGO_SECRET_KEY'))
        self.assertFalse(settings.SECRET_KEY.startswith('django-insecure-'))

    def test_settings_source_contains_no_hardcoded_secret_key(self):
        settings_dir = Path(settings.BASE_DIR) / 'config' / 'settings'
        settings_files = sorted(settings_dir.glob('*.py'))
        self.assertTrue(settings_files, 'No settings modules found')

        for path in settings_files:
            with self.subTest(settings_file=path.name):
                source = path.read_text(encoding='utf-8')
                self.assertNotIn('django-insecure-', source)
                self.assertNotRegex(source, r"SECRET_KEY\s*=\s*['\"]")
